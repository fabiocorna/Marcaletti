"""Finestra di stampa con anteprima (sul modello di Acrobat).

A sinistra stampante e opzioni, a destra l'anteprima del foglio: carta, area
stampabile e pagina posizionata come uscirà, sfogliabile tra le pagine scelte.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import pymupdf
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPageLayout, QPen, QPixmap, QTransform
from PySide6.QtPrintSupport import QPageSetupDialog, QPrinter, QPrinterInfo
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout,
                               QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QProgressDialog, QPushButton, QRadioButton, QSpinBox, QToolButton, QVBoxLayout,
                               QWidget)

from .document import PdfDocument, parse_page_ranges

FIT, ACTUAL, SHRINK, CUSTOM, POSTER = "fit", "actual", "shrink", "custom", "poster"
MM = 72 / 25.4
PDF_FILE_TARGET = "Salva come file PDF"
ALL, CURRENT, SELECTED, RANGE = "all", "current", "selected", "range"


@dataclass
class PrintOptions:
    pages_mode: str = ALL
    ranges: str = ""
    subset: str = "all"        # all, odd, even (rispetto alle pagine scelte)
    reverse: bool = False
    sizing: str = FIT
    scale: float = 100.0
    auto_rotate: bool = True
    grayscale: bool = False
    annotations: bool = True
    duplex: str = "none"       # none, long, short
    copies: int = 1
    collate: bool = True
    poster_scale: float = 100.0   # scala della tavola nella stampa a poster
    overlap_mm: float = 10.0      # sovrapposizione tra fogli vicini, per incollarli
    cut_marks: bool = True
    labels: bool = True


@dataclass
class Tile:
    row: int
    col: int
    label: str
    src: pymupdf.Rect     # parte della pagina (coordinate della pagina mostrata)
    dst: tuple            # (x, y, larghezza, altezza) sul foglio, in punti
    last_col: bool
    last_row: bool
    overlap_x: float = 0.0  # sovrapposizione effettiva con il foglio a destra / sotto (punti)
    overlap_y: float = 0.0
    rotated: bool = False   # tavola girata di 90° per usare meno fogli
    page_h: float = 0.0     # altezza della pagina originale (per tornare alle sue coordinate)
    sheet: tuple = (0, 0, 0, 0)               # area stampabile del foglio
    grid: pymupdf.Rect = None                 # foglio intero riportato sulla tavola (anteprima)

    def page_clip(self) -> pymupdf.Rect:
        """Parte da disegnare nelle coordinate della pagina (tenendo conto della rotazione)."""
        if not self.rotated:
            return self.src
        # Rotazione oraria di 90°: (x, y) → (H - y, x); all'inverso x = v, y = H - u
        u0, v0, u1, v1 = self.src
        return pymupdf.Rect(v0, self.page_h - u1, v1, self.page_h - u0)


# --------------------------------------------------------------- calcoli puri
def compute_pages(opts: PrintOptions, count: int, current: int, selected: list[int]) -> list[int]:
    """Indici (base 0) delle pagine da stampare, nell'ordine di stampa."""
    if opts.pages_mode == CURRENT:
        pages = [current]
    elif opts.pages_mode == SELECTED:
        pages = sorted(set(selected)) or [current]
    elif opts.pages_mode == RANGE:
        pages = [p for a, b in parse_page_ranges(opts.ranges, count) for p in range(a, b + 1)]
    else:
        pages = list(range(count))
    if opts.subset == "odd":
        pages = [p for p in pages if (p + 1) % 2 == 1]
    elif opts.subset == "even":
        pages = [p for p in pages if (p + 1) % 2 == 0]
    if opts.reverse:
        pages.reverse()
    return pages


def placement(page_w: float, page_h: float, paper_w: float, paper_h: float, printable: tuple,
              sizing: str = FIT, scale: float = 100.0, auto_rotate: bool = True):
    """Dove va la pagina sul foglio, in punti: (ruota_90, x, y, larghezza, altezza, scala)."""
    rotate = False
    if auto_rotate and abs(page_w - page_h) > 1 and (page_w > page_h) != (paper_w > paper_h):
        rotate = True
        page_w, page_h = page_h, page_w
    ax, ay, aw, ah = printable
    fit = min(aw / page_w, ah / page_h)
    s = {FIT: fit, ACTUAL: 1.0, SHRINK: min(1.0, fit), CUSTOM: scale / 100.0}[sizing]
    w, h = page_w * s, page_h * s
    return rotate, ax + (aw - w) / 2, ay + (ah - h) / 2, w, h, s


def poster_tiles(page_w: float, page_h: float, printable: tuple, scale: float = 100.0,
                 overlap_mm: float = 10.0, auto_rotate: bool = False) -> tuple[int, int, list[Tile]]:
    """Divide la pagina (alla scala indicata) in fogli: ritorna (colonne, righe, fogli).
    I fogli vicini si sovrappongono di ``overlap_mm`` per poterli rifilare e incollare.
    Con ``auto_rotate`` la tavola viene girata di 90° se così servono meno fogli."""
    straight = _poster_grid(page_w, page_h, printable, scale, overlap_mm)
    if auto_rotate and abs(page_w - page_h) > 1:
        turned = _poster_grid(page_h, page_w, printable, scale, overlap_mm)
        if len(turned[2]) < len(straight[2]):
            for t in turned[2]:
                t.rotated, t.page_h = True, page_h
            return turned
    return straight


def _poster_grid(page_w: float, page_h: float, printable: tuple, scale: float,
                 overlap_mm: float) -> tuple[int, int, list[Tile]]:
    """Griglia di fogli con sovrapposizione fissa e tavola centrata (come il «poster» di Acrobat):
    ogni foglio mostra una parte diversa, i fogli esterni hanno margini bianchi."""
    ax, ay, aw, ah = printable
    s = scale / 100.0
    big_w, big_h = page_w * s, page_h * s
    ov = max(0.0, min(overlap_mm * MM, min(aw, ah) * 0.4))
    ov_min = min(ov, max(3 * MM, ov / 2))

    def axis(size: float, tile: float) -> tuple[int, float]:
        """Numero di fogli e sovrapposizione effettiva lungo un asse."""
        if size <= tile + 0.5:
            return 1, 0.0
        n = math.ceil((size - ov) / (tile - ov) - 1e-6)
        # Se riducendo la sovrapposizione (fino a metà, minimo 3 mm) basta un foglio in meno, lo si risparmia
        if n > 2 and (n - 1) * tile - (n - 2) * ov_min >= size - 0.5:
            return n - 1, min(ov, ((n - 1) * tile - size) / (n - 2))
        return n, ov

    cols, ov_x = axis(big_w, aw)
    rows, ov_y = axis(big_h, ah)
    off_x = ((cols * aw - (cols - 1) * ov_x) - big_w) / 2   # margine per centrare la tavola
    off_y = ((rows * ah - (rows - 1) * ov_y) - big_h) / 2
    tiles = []
    for r in range(rows):
        for c in range(cols):
            gx, gy = c * (aw - ov_x) - off_x, r * (ah - ov_y) - off_y   # foglio sulla tavola ingrandita
            x0, y0 = max(0.0, gx), max(0.0, gy)
            x1, y1 = min(big_w, gx + aw), min(big_h, gy + ah)
            src = pymupdf.Rect(x0 / s, y0 / s, x1 / s, y1 / s)
            dst = (ax + (x0 - gx), ay + (y0 - gy), x1 - x0, y1 - y0)
            label = (chr(65 + r) if r < 26 else f"R{r + 1}") + str(c + 1)
            t = Tile(r, c, label, src, dst, c == cols - 1, r == rows - 1, ov_x, ov_y)
            t.sheet = (ax, ay, aw, ah)
            t.grid = pymupdf.Rect(gx / s, gy / s, (gx + aw) / s, (gy + ah) / s)
            tiles.append(t)
    return cols, rows, tiles


def count_sheets(doc: PdfDocument, pages: list[int], printer_geometry: tuple, opts: PrintOptions) -> int:
    """Fogli per copia (considerando i poster)."""
    if opts.sizing != POSTER:
        return len(pages)
    _w, _h, printable = printer_geometry
    return sum(len(poster_tiles(doc.page(i).rect.width, doc.page(i).rect.height, printable,
                                opts.poster_scale, opts.overlap_mm, opts.auto_rotate)[2]) for i in pages)


def sheets_needed(n_pages: int, copies: int, duplex: bool) -> int:
    per_copy = math.ceil(n_pages / 2) if duplex else n_pages
    return per_copy * copies


MAX_RENDER_PIXELS = 60_000_000  # circa 180 MB a colori per pagina


def render_page(page: pymupdf.Page, dpi: float, grayscale: bool, annotations: bool) -> QImage:
    from .viewer import pixmap_to_qimage
    cs = pymupdf.csGRAY if grayscale else pymupdf.csRGB
    # Limite di sicurezza per le tavole molto grandi
    pixels = (page.rect.width * dpi / 72) * (page.rect.height * dpi / 72)
    if pixels > MAX_RENDER_PIXELS:
        dpi *= (MAX_RENDER_PIXELS / pixels) ** 0.5
    pix = page.get_pixmap(dpi=max(1, int(round(dpi))), colorspace=cs, annots=annotations, alpha=False)
    return pixmap_to_qimage(pix)


def render_clip(page: pymupdf.Page, clip: pymupdf.Rect, dpi: float, grayscale: bool, annotations: bool) -> QImage:
    from .viewer import pixmap_to_qimage
    cs = pymupdf.csGRAY if grayscale else pymupdf.csRGB
    pixels = (clip.width * dpi / 72) * (clip.height * dpi / 72)
    if pixels > MAX_RENDER_PIXELS:
        dpi *= (MAX_RENDER_PIXELS / pixels) ** 0.5
    pix = page.get_pixmap(dpi=max(1, int(round(dpi))), clip=clip, colorspace=cs, annots=annotations, alpha=False)
    return pixmap_to_qimage(pix)


def _draw_tile_marks(painter: QPainter, tile: Tile, total: tuple[int, int], page_no: int, k: float,
                     opts: PrintOptions) -> None:
    """Segni di taglio (dove inizia il foglio successivo) e sigla del foglio."""
    from PySide6.QtGui import QFont
    x, y, w, h = tile.sheet
    if opts.cut_marks:
        painter.setPen(QPen(QColor(120, 120, 120), max(1.0, 0.4 * k), Qt.DashLine))
        # Dove inizia il foglio successivo: si rifila qui e si incolla il resto sotto il vicino
        if not tile.last_col and tile.overlap_x > 0:
            cx = (x + w - tile.overlap_x) * k
            painter.drawLine(QPointF(cx, y * k), QPointF(cx, (y + h) * k))
        if not tile.last_row and tile.overlap_y > 0:
            cy = (y + h - tile.overlap_y) * k
            painter.drawLine(QPointF(x * k, cy), QPointF((x + w) * k, cy))
    if opts.labels:
        cols, rows = total
        font = QFont("Arial")
        font.setPixelSize(max(6, int(7 * k)))
        painter.setFont(font)
        text = f" {tile.label}  ·  {rows}×{cols} fogli  ·  pagina {page_no + 1} "
        box = QRectF(x * k + 2 * k, (y + h) * k - 11 * k, len(text) * 4.2 * k, 9 * k)
        painter.fillRect(box, QColor(255, 255, 255, 220))
        painter.setPen(QColor(90, 90, 90))
        painter.drawText(box, Qt.AlignVCenter | Qt.AlignLeft, text)


def paper_geometry(printer: QPrinter) -> tuple[float, float, tuple]:
    """Foglio e area stampabile in punti. L'area si ricava dai margini, che restano validi
    anche in modalità a pagina intera (dove paintRect coincide con tutto il foglio)."""
    layout = printer.pageLayout()
    full = layout.fullRect(QPageLayout.Point)
    m = layout.margins(QPageLayout.Point)
    printable = (m.left(), m.top(), full.width() - m.left() - m.right(), full.height() - m.top() - m.bottom())
    return full.width(), full.height(), printable


def configure_printer(printer: QPrinter, opts: PrintOptions, title: str) -> None:
    printer.setDocName(title)
    printer.setCopyCount(max(1, opts.copies))
    printer.setCollateCopies(opts.collate)
    printer.setColorMode(QPrinter.GrayScale if opts.grayscale else QPrinter.Color)
    printer.setDuplex({"none": QPrinter.DuplexNone, "long": QPrinter.DuplexLongSide,
                       "short": QPrinter.DuplexShortSide}[opts.duplex])


class PrintCancelled(Exception):
    pass


def print_pages(doc: PdfDocument, pages: list[int], printer: QPrinter, opts: PrintOptions,
                progress=None) -> int:
    """Stampa le pagine sulla stampante. Ritorna le pagine stampate; se l'utente annulla,
    il lavoro viene interrotto (niente stampa parziale) e si solleva PrintCancelled."""
    paper_w, paper_h, printable = paper_geometry(printer)
    printer.setFullPage(True)  # coordinate dal bordo del foglio: l'area stampabile è già in printable
    base_dpi = min(printer.resolution(), 300)
    px_per_pt = printer.resolution() / 72.0
    painter = QPainter()
    if not painter.begin(printer):
        raise RuntimeError("Impossibile avviare la stampa: controlla che la stampante sia disponibile")
    done = 0
    aborted = False
    try:
        if opts.sizing == POSTER:
            jobs = []
            for i in pages:
                page = doc.page(i)
                cols, rows, tiles = poster_tiles(page.rect.width, page.rect.height, printable,
                                                 opts.poster_scale, opts.overlap_mm, opts.auto_rotate)
                jobs += [(i, t, (cols, rows)) for t in tiles]
            s = opts.poster_scale / 100.0
            dpi = max(72.0, min(base_dpi * s, 600.0))
            for n, (i, tile, total) in enumerate(jobs):
                if progress is not None and not progress(n, len(jobs)):
                    aborted = True
                    break
                if n:
                    printer.newPage()
                img = render_clip(doc.page(i), tile.page_clip(), dpi, opts.grayscale, opts.annotations)
                if tile.rotated:
                    img = img.transformed(QTransform().rotate(90))
                x, y, w, h = tile.dst
                painter.drawImage(QRectF(x * px_per_pt, y * px_per_pt, w * px_per_pt, h * px_per_pt), img)
                _draw_tile_marks(painter, tile, total, i, px_per_pt, opts)
                done += 1
            pages = []  # già stampate come poster
        for n, i in enumerate(pages):
            if progress is not None and not progress(n, len(pages)):
                aborted = True
                break
            if n:
                printer.newPage()
            page = doc.page(i)
            rotate, x, y, w, h, s = placement(page.rect.width, page.rect.height, paper_w, paper_h, printable,
                                              opts.sizing, opts.scale, opts.auto_rotate)
            # Risoluzione proporzionale alla scala: niente immagini enormi per le tavole ridotte
            dpi = max(72.0, min(base_dpi * s, 600.0))
            img = render_page(page, dpi, opts.grayscale, opts.annotations)
            if rotate:
                img = img.transformed(QTransform().rotate(90))
            target = QRectF(x * px_per_pt, y * px_per_pt, w * px_per_pt, h * px_per_pt)
            painter.drawImage(target, img)
            done += 1
    except Exception:
        aborted = True
        printer.abort()
        raise
    finally:
        if aborted and printer.printerState() == QPrinter.Active:
            printer.abort()
        painter.end()
    if aborted:
        raise PrintCancelled()
    return done


# ------------------------------------------------------------------ anteprima
class SheetPreview(QWidget):
    """Disegna il foglio con la pagina posizionata come verrà stampata."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 460)
        self._paper = (595.0, 842.0, (18, 18, 559, 806))
        self._page_img: QImage | None = None
        self._place = None

    def set_sheet(self, paper_w, paper_h, printable, page_img, place) -> None:
        self._paper = (paper_w, paper_h, printable)
        self._page_img = page_img
        self._place = place
        self._poster = None
        self.update()

    def set_poster(self, page_img, page_rect: pymupdf.Rect, tiles: list, highlight: int | None = None) -> None:
        """Vista d'insieme della tavola con la griglia dei fogli in cui verrà divisa."""
        self._poster = (page_img, page_rect, tiles, highlight)
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(420, 560)

    def paintEvent(self, _e) -> None:
        if getattr(self, "_poster", None):
            self._paint_poster()
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#e9ebee"))
        pw, ph, (ax, ay, aw, ah) = self._paper
        k = min((self.width() - 30) / pw, (self.height() - 30) / ph)
        ox, oy = (self.width() - pw * k) / 2, (self.height() - ph * k) / 2
        p.fillRect(QRectF(ox + 4, oy + 4, pw * k, ph * k), QColor(0, 0, 0, 50))  # ombra
        p.fillRect(QRectF(ox, oy, pw * k, ph * k), Qt.white)
        p.setPen(QPen(QColor("#c0c4ca"), 1, Qt.DashLine))
        p.drawRect(QRectF(ox + ax * k, oy + ay * k, aw * k, ah * k))
        if self._page_img is not None and self._place is not None:
            rotate, x, y, w, h, _s = self._place
            img = self._page_img.transformed(QTransform().rotate(90)) if rotate else self._page_img
            target = QRectF(ox + x * k, oy + y * k, w * k, h * k)
            p.save()
            p.setClipRect(QRectF(ox, oy, pw * k, ph * k))  # ciò che esce dal foglio non si stampa
            p.drawImage(target, img)
            p.restore()
            p.setPen(QPen(QColor("#8a8f98"), 0.8))
            p.drawRect(target.intersected(QRectF(ox, oy, pw * k, ph * k)))
        p.end()


    def _paint_poster(self) -> None:
        from PySide6.QtGui import QFont
        img, rect, tiles, hl = self._poster
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#e9ebee"))
        # Ingombro complessivo: tavola più eventuali parti di fogli che sporgono
        ext = pymupdf.Rect(rect)
        for t in tiles:
            if t.grid is not None:
                ext |= t.grid
        k = min((self.width() - 30) / ext.width, (self.height() - 30) / ext.height)
        ox = (self.width() - ext.width * k) / 2 - ext.x0 * k
        oy = (self.height() - ext.height * k) / 2 - ext.y0 * k
        page = QRectF(ox, oy, rect.width * k, rect.height * k)
        p.fillRect(page.translated(4, 4), QColor(0, 0, 0, 50))
        p.fillRect(page, Qt.white)
        if img is not None:
            p.drawImage(page, img)
        font = QFont("Arial")
        font.setPixelSize(13)
        font.setBold(True)
        p.setFont(font)
        for n, t in enumerate(tiles):
            g = t.grid if t.grid is not None else t.src
            r = QRectF(ox + g.x0 * k, oy + g.y0 * k, g.width * k, g.height * k)
            if n == hl:
                p.fillRect(r, QColor(0, 120, 215, 45))
            p.setPen(QPen(QColor(0, 120, 215), 1.6 if n == hl else 1.0, Qt.DashLine))
            p.drawRect(r)
            p.setPen(QColor(0, 90, 180))
            p.drawText(r.adjusted(4, 2, 0, 0), Qt.AlignLeft | Qt.AlignTop, t.label)
        p.end()


# ----------------------------------------------------------------- finestra
class PrintDialog(QDialog):
    printed = Signal(int)

    def __init__(self, doc: PdfDocument, current: int, selected: list[int], settings=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Stampa")
        self.doc = doc
        self.current = current
        self.selected = selected
        self.settings = settings
        self.printer: QPrinter | None = None
        self._paper_chosen = False
        self._pages: list[int] = []
        self._preview_index = 0
        self._img_cache: dict = {}

        root = QHBoxLayout(self)
        left = QVBoxLayout()
        root.addLayout(left, 0)

        # Stampante
        g = QGroupBox("Stampante")
        f = QFormLayout(g)
        self.printer_combo = QComboBox()
        names = QPrinterInfo.availablePrinterNames()
        default = QPrinterInfo.defaultPrinterName()
        last = settings.value("print/printer", "") if settings else ""
        self.printer_combo.addItems(names)
        self.printer_combo.addItem(PDF_FILE_TARGET)
        pick = last if last in names + [PDF_FILE_TARGET] else default
        if pick in names + [PDF_FILE_TARGET]:
            self.printer_combo.setCurrentText(pick)
        row = QHBoxLayout()
        row.addWidget(self.printer_combo, 1)
        self.props_btn = QPushButton("Carta…")
        self.props_btn.setToolTip("Formato carta, orientamento e margini")
        row.addWidget(self.props_btn)
        self.driver_btn = QPushButton("Proprietà…")
        self.driver_btn.setToolTip("Impostazioni del driver della stampante (cassetto, qualità, finitura…)")
        row.addWidget(self.driver_btn)
        f.addRow(row)
        self.copies = QSpinBox(minimum=1, maximum=999, value=1)
        self.collate = QCheckBox("Fascicola")
        self.collate.setChecked(True)
        crow = QHBoxLayout()
        crow.addWidget(self.copies)
        crow.addWidget(self.collate)
        crow.addStretch()
        f.addRow("Copie:", crow)
        left.addWidget(g)

        # Pagine
        g = QGroupBox("Pagine da stampare")
        grid = QGridLayout(g)
        self.pages_group = QButtonGroup(self)
        self.r_all = QRadioButton(f"Tutte ({doc.page_count})")
        self.r_current = QRadioButton(f"Pagina corrente ({current + 1})")
        self.r_selected = QRadioButton(f"Pagine selezionate nelle miniature ({len(selected)})")
        self.r_selected.setEnabled(len(selected) > 1)
        self.r_range = QRadioButton("Pagine:")
        self.range_edit = QLineEdit()
        self.range_edit.setPlaceholderText("es. 1-3, 5, 8-")
        for k, r in enumerate((self.r_all, self.r_current, self.r_selected)):
            self.pages_group.addButton(r)
            grid.addWidget(r, k, 0, 1, 2)
        self.pages_group.addButton(self.r_range)
        grid.addWidget(self.r_range, 3, 0)
        grid.addWidget(self.range_edit, 3, 1)
        self.range_error = QLabel()
        self.range_error.setStyleSheet("color:#b00020")
        grid.addWidget(self.range_error, 4, 0, 1, 2)
        self.subset = QComboBox()
        self.subset.addItem("Tutte le pagine scelte", "all")
        self.subset.addItem("Solo pagine dispari", "odd")
        self.subset.addItem("Solo pagine pari", "even")
        grid.addWidget(QLabel("Stampa:"), 5, 0)
        grid.addWidget(self.subset, 5, 1)
        self.reverse = QCheckBox("Ordine inverso")
        grid.addWidget(self.reverse, 6, 0, 1, 2)
        (self.r_selected if len(selected) > 1 else self.r_all).setChecked(True)
        left.addWidget(g)

        # Dimensioni
        g = QGroupBox("Dimensioni e orientamento")
        grid = QGridLayout(g)
        self.sizing_group = QButtonGroup(self)
        self.s_fit = QRadioButton("Adatta al foglio")
        self.s_actual = QRadioButton("Dimensioni reali (100%)")
        self.s_shrink = QRadioButton("Riduci solo le pagine più grandi del foglio")
        self.s_custom = QRadioButton("Scala personalizzata:")
        self.scale = QDoubleSpinBox(minimum=10, maximum=400, value=100, suffix=" %", decimals=0)
        for k, r in enumerate((self.s_fit, self.s_actual, self.s_shrink)):
            self.sizing_group.addButton(r)
            grid.addWidget(r, k, 0, 1, 2)
        self.sizing_group.addButton(self.s_custom)
        grid.addWidget(self.s_custom, 3, 0)
        grid.addWidget(self.scale, 3, 1)
        self.auto_rotate = QCheckBox("Ruota automaticamente in base al foglio")
        self.auto_rotate.setChecked(True)
        grid.addWidget(self.auto_rotate, 4, 0, 1, 2)
        self.s_poster = QRadioButton("Poster: dividi le tavole grandi su più fogli")
        self.s_poster.setToolTip("Per stampare per esempio un A1 su più fogli A4 o A3 da rifilare e incollare")
        self.sizing_group.addButton(self.s_poster)
        grid.addWidget(self.s_poster, 5, 0, 1, 2)
        prow = QHBoxLayout()
        self.poster_scale = QDoubleSpinBox(minimum=10, maximum=1000, value=100, suffix=" %", decimals=0)
        self.poster_scale.setToolTip("100% = dimensioni reali della tavola")
        self.overlap = QDoubleSpinBox(minimum=0, maximum=50, value=10, suffix=" mm", decimals=0)
        self.overlap.setToolTip("Sovrapposizione tra fogli vicini, per rifilare e incollare")
        prow.addWidget(QLabel("Scala"))
        prow.addWidget(self.poster_scale)
        prow.addWidget(QLabel("Sovrapposizione"))
        prow.addWidget(self.overlap)
        grid.addLayout(prow, 6, 0, 1, 2)
        mrow = QHBoxLayout()
        self.cut_marks = QCheckBox("Linee di taglio")
        self.cut_marks.setChecked(True)
        self.labels = QCheckBox("Sigle dei fogli (A1, A2, B1…)")
        self.labels.setChecked(True)
        mrow.addWidget(self.cut_marks)
        mrow.addWidget(self.labels)
        grid.addLayout(mrow, 7, 0, 1, 2)
        self.s_fit.setChecked(True)
        left.addWidget(g)

        # Opzioni
        g = QGroupBox("Opzioni")
        f = QFormLayout(g)
        self.duplex = QComboBox()
        self.duplex.addItem("Solo fronte", "none")
        self.duplex.addItem("Fronte-retro (lato lungo)", "long")
        self.duplex.addItem("Fronte-retro (lato corto)", "short")
        f.addRow("Fronte-retro:", self.duplex)
        self.gray = QCheckBox("Bianco e nero (scala di grigi)")
        self.annots = QCheckBox("Stampa commenti, evidenziazioni e timbri")
        self.annots.setChecked(True)
        f.addRow(self.gray)
        f.addRow(self.annots)
        left.addWidget(g)
        left.addStretch()

        # Anteprima
        right = QVBoxLayout()
        root.addLayout(right, 1)
        right.addWidget(QLabel("<b>Anteprima</b>"))
        self.preview = SheetPreview()
        right.addWidget(self.preview, 1)
        nav = QHBoxLayout()
        self.first_btn = QToolButton(text="⏮")
        self.prev_btn = QToolButton(text="◀")
        self.nav_label = QLabel()
        self.nav_label.setAlignment(Qt.AlignCenter)
        self.next_btn = QToolButton(text="▶")
        self.last_btn = QToolButton(text="⏭")
        for w_ in (self.first_btn, self.prev_btn):
            nav.addWidget(w_)
        nav.addWidget(self.nav_label, 1)
        for w_ in (self.next_btn, self.last_btn):
            nav.addWidget(w_)
        right.addLayout(nav)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        right.addWidget(self.summary)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.print_btn = QPushButton("Stampa")
        self.print_btn.setDefault(True)
        cancel = QPushButton("Annulla")
        buttons.addWidget(self.print_btn)
        buttons.addWidget(cancel)
        right.addLayout(buttons)

        # Collegamenti
        self.printer_combo.currentIndexChanged.connect(self._printer_changed)
        self.props_btn.clicked.connect(self._page_setup)
        self.driver_btn.clicked.connect(self._driver_settings)
        # Nei gruppi di pulsanti si aggiorna solo per quello che si attiva (non anche per quello che si spegne)
        for group in (self.pages_group, self.sizing_group):
            group.buttonToggled.connect(lambda _b, checked: checked and self._refresh())
        for w_ in (self.reverse, self.auto_rotate, self.gray, self.annots, self.cut_marks, self.labels):
            w_.toggled.connect(self._refresh)
        self.poster_scale.valueChanged.connect(lambda _v: self._select_or_refresh(self.s_poster))
        self.overlap.valueChanged.connect(lambda _v: self._select_or_refresh(self.s_poster))
        for w_ in (self.subset, self.duplex):
            w_.currentIndexChanged.connect(self._refresh)
        self.copies.valueChanged.connect(self._refresh)
        self.scale.valueChanged.connect(lambda _v: self._select_or_refresh(self.s_custom))
        self.range_edit.textEdited.connect(lambda _t: self._select_or_refresh(self.r_range))
        self.first_btn.clicked.connect(lambda: self._go(0))
        self.prev_btn.clicked.connect(lambda: self._go(self._preview_index - 1))
        self.next_btn.clicked.connect(lambda: self._go(self._preview_index + 1))
        self.last_btn.clicked.connect(lambda: self._go(len(self._pages) - 1))
        self.print_btn.clicked.connect(self._print)
        cancel.clicked.connect(self.reject)
        self._printer_changed()
        self.resize(980, 700)

    # ------------------------------------------------------------- stato
    def options(self) -> PrintOptions:
        mode = (ALL if self.r_all.isChecked() else CURRENT if self.r_current.isChecked()
                else SELECTED if self.r_selected.isChecked() else RANGE)
        sizing = (FIT if self.s_fit.isChecked() else ACTUAL if self.s_actual.isChecked()
                  else SHRINK if self.s_shrink.isChecked() else POSTER if self.s_poster.isChecked() else CUSTOM)
        return PrintOptions(pages_mode=mode, ranges=self.range_edit.text(), subset=self.subset.currentData(),
                            reverse=self.reverse.isChecked(), sizing=sizing, scale=self.scale.value(),
                            auto_rotate=self.auto_rotate.isChecked(), grayscale=self.gray.isChecked(),
                            annotations=self.annots.isChecked(), duplex=self.duplex.currentData(),
                            copies=self.copies.value(), collate=self.collate.isChecked(),
                            poster_scale=self.poster_scale.value(), overlap_mm=self.overlap.value(),
                            cut_marks=self.cut_marks.isChecked(), labels=self.labels.isChecked())

    def _printer_changed(self) -> None:
        name = self.printer_combo.currentText()
        old = self.printer
        if name in QPrinterInfo.availablePrinterNames():
            self.printer = QPrinter(QPrinterInfo.printerInfo(name), QPrinter.HighResolution)
        else:
            self.printer = QPrinter(QPrinter.HighResolution)
            self.printer.setOutputFormat(QPrinter.PdfFormat)  # «Salva come file PDF»
        if old is not None and self._paper_chosen:
            # Mantiene formato e orientamento scelti con «Carta…»
            self.printer.setPageSize(old.pageLayout().pageSize())
            self.printer.setPageOrientation(old.pageLayout().orientation())
        self.driver_btn.setEnabled(self.printer.outputFormat() == QPrinter.NativeFormat)
        self._refresh()

    def _page_setup(self) -> None:
        if self.printer is not None and QPageSetupDialog(self.printer, self).exec():
            self._paper_chosen = True
            self._refresh()

    def _driver_settings(self) -> None:
        """Finestra di Windows della stampante, con il pulsante Preferenze del driver."""
        from PySide6.QtPrintSupport import QAbstractPrintDialog, QPrintDialog
        dlg = QPrintDialog(self.printer, self)
        dlg.setOption(QAbstractPrintDialog.PrintPageRange, False)
        dlg.setOption(QAbstractPrintDialog.PrintSelection, False)
        dlg.setOption(QAbstractPrintDialog.PrintCurrentPage, False)
        dlg.setWindowTitle("Proprietà della stampante")
        if dlg.exec():
            name = self.printer.printerName()
            if name and name != self.printer_combo.currentText():
                self.printer_combo.blockSignals(True)
                self.printer_combo.setCurrentText(name)
                self.printer_combo.blockSignals(False)
            self._paper_chosen = True
            self._refresh()

    def _refresh(self, *_args) -> None:
        opts = self.options()
        try:
            self._pages = compute_pages(opts, self.doc.page_count, self.current, self.selected)
            self.range_error.setText("")
        except ValueError as exc:
            self._pages = []
            self.range_error.setText(str(exc) if opts.pages_mode == RANGE and opts.ranges.strip()
                                     else "Indica le pagine, es. 1-3, 5, 8-")
        n = len(self._pages)
        self.print_btn.setEnabled(n > 0 and self.printer is not None)
        self.print_btn.setText("Salva PDF…" if self._to_file() else "Stampa")
        self._preview_index = min(self._preview_index, max(0, n - 1))
        poster = opts.sizing == POSTER
        for w_ in (self.poster_scale, self.overlap, self.cut_marks, self.labels):
            w_.setEnabled(poster)
        per_copy = count_sheets(self.doc, self._pages, paper_geometry(self.printer), opts) if n else 0
        sheets = sheets_needed(per_copy, opts.copies, opts.duplex != "none")
        if n and poster:
            self.summary.setText(f"<b>{n}</b> pagine divise in <b>{per_copy}</b> fogli"
                                 + (f" × {opts.copies} copie" if opts.copies > 1 else "")
                                 + f": in tutto <b>{sheets}</b> fogli.")
        elif n:
            self.summary.setText(f"Verranno stampate <b>{n}</b> pagine"
                                 + (f" × {opts.copies} copie" if opts.copies > 1 else "")
                                 + f" su <b>{sheets}</b> fogli"
                                 + (" (fronte-retro)" if opts.duplex != "none" else "") + ".")
        else:
            self.summary.setText("Nessuna pagina da stampare.")
        self._update_preview()

    def _select_or_refresh(self, radio: QRadioButton) -> None:
        if radio.isChecked():
            self._refresh()
        else:
            radio.setChecked(True)  # l'attivazione aggiorna già l'anteprima

    def _to_file(self) -> bool:
        return self.printer is not None and self.printer.outputFormat() == QPrinter.PdfFormat

    def _go(self, index: int) -> None:
        if self._pages:
            self._preview_index = max(0, min(index, len(self._pages) - 1))
            self._update_preview()

    def _update_preview(self) -> None:
        n = len(self._pages)
        for b in (self.first_btn, self.prev_btn):
            b.setEnabled(self._preview_index > 0)
        for b in (self.next_btn, self.last_btn):
            b.setEnabled(self._preview_index < n - 1)
        paper_w, paper_h, printable = paper_geometry(self.printer)
        if not n:
            self.nav_label.setText("—")
            self.preview.set_sheet(paper_w, paper_h, printable, None, None)
            return
        opts = self.options()
        i = self._pages[self._preview_index]
        page = self.doc.page(i)
        self.nav_label.setText(f"Foglio {self._preview_index + 1} di {n} — pagina {i + 1} del documento")
        key = (i, opts.grayscale, opts.annotations)
        if key not in self._img_cache:
            self._img_cache[key] = render_page(page, 60, opts.grayscale, opts.annotations)
        if opts.sizing == POSTER:
            cols, rows, tiles = poster_tiles(page.rect.width, page.rect.height, printable,
                                             opts.poster_scale, opts.overlap_mm, opts.auto_rotate)
            img, rect = self._img_cache[key], page.rect
            if tiles and tiles[0].rotated:  # anteprima della tavola girata come verrà stampata
                img = img.transformed(QTransform().rotate(90))
                rect = pymupdf.Rect(0, 0, page.rect.height, page.rect.width)
            self.preview.set_poster(img, rect, tiles)
            self.nav_label.setText(f"Pagina {i + 1} del documento: {rows} × {cols} = {len(tiles)} fogli "
                                   f"(scala {opts.poster_scale:.0f}%)")
            return
        place = placement(page.rect.width, page.rect.height, paper_w, paper_h, printable,
                          opts.sizing, opts.scale, opts.auto_rotate)
        self.preview.set_sheet(paper_w, paper_h, printable, self._img_cache[key], place)
        if place[5] < 0.995 or place[5] > 1.005:
            self.nav_label.setText(self.nav_label.text() + f" — scala {place[5] * 100:.0f}%")

    # ------------------------------------------------------------- stampa
    def _print(self) -> None:
        opts = self.options()
        if not self._pages or self.printer is None:
            return
        if self._to_file():
            from PySide6.QtWidgets import QFileDialog
            import os
            base = os.path.splitext(self.doc.path or self.doc.title)[0]
            out, _ = QFileDialog.getSaveFileName(self, "Salva come file PDF", base + "_stampa.pdf", "PDF (*.pdf)")
            if not out:
                return
            self.printer.setOutputFileName(out)
        configure_printer(self.printer, opts, self.doc.title)
        total = count_sheets(self.doc, self._pages, paper_geometry(self.printer), opts)
        progress = QProgressDialog("Stampa in corso…", "Annulla", 0, total, self)
        progress.setWindowModality(Qt.WindowModal)

        def step(n, total):
            progress.setValue(n)
            progress.setLabelText(f"Invio del foglio {n + 1} di {total} alla stampante…")
            return not progress.wasCanceled()
        try:
            done = print_pages(self.doc, self._pages, self.printer, opts, step)
        except PrintCancelled:
            progress.close()
            QMessageBox.information(self, "Stampa", "Stampa annullata: alla stampante non è stato inviato nulla.")
            return
        except Exception as exc:
            progress.close()
            QMessageBox.critical(self, "Stampa", str(exc))
            return
        progress.close()
        if self.settings is not None:
            self.settings.setValue("print/printer", self.printer_combo.currentText())
        self.printed.emit(done)
        self.accept()
