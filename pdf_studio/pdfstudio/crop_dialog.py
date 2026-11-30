"""Finestra «Ritaglia pagine»: margini in millimetri o bordi bianchi automatici, con anteprima."""
from __future__ import annotations

import pymupdf
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QGridLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QRadioButton, QVBoxLayout, QWidget)

from .document import PdfDocument, parse_page_ranges

MM = 72 / 25.4


class CropPreview(QWidget):
    """Pagina con il riquadro di ritaglio: ciò che verrà tolto è oscurato."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(300, 380)
        self._img = None
        self._page_rect = pymupdf.Rect(0, 0, 595, 842)
        self._crop: pymupdf.Rect | None = None

    def set_page(self, img, page_rect: pymupdf.Rect, crop: pymupdf.Rect | None) -> None:
        self._img, self._page_rect, self._crop = img, page_rect, crop
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(340, 440)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#e9ebee"))
        pw, ph = self._page_rect.width, self._page_rect.height
        k = min((self.width() - 24) / pw, (self.height() - 24) / ph)
        ox, oy = (self.width() - pw * k) / 2, (self.height() - ph * k) / 2
        page = QRectF(ox, oy, pw * k, ph * k)
        p.fillRect(page.translated(3, 3), QColor(0, 0, 0, 45))
        p.fillRect(page, Qt.white)
        if self._img is not None:
            p.drawImage(page, self._img)
        if self._crop is not None:
            c = self._crop
            keep = QRectF(ox + c.x0 * k, oy + c.y0 * k, c.width * k, c.height * k)
            shade = QColor(40, 40, 40, 140)
            p.fillRect(QRectF(page.left(), page.top(), page.width(), keep.top() - page.top()), shade)
            p.fillRect(QRectF(page.left(), keep.bottom(), page.width(), page.bottom() - keep.bottom()), shade)
            p.fillRect(QRectF(page.left(), keep.top(), keep.left() - page.left(), keep.height()), shade)
            p.fillRect(QRectF(keep.right(), keep.top(), page.right() - keep.right(), keep.height()), shade)
            p.setPen(QPen(QColor(0, 120, 215), 1.5, Qt.DashLine))
            p.drawRect(keep)
        p.end()


class CropDialog(QDialog):
    def __init__(self, doc: PdfDocument, current: int, selected: list[int],
                 margins_mm: tuple[float, float, float, float] | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ritaglia pagine")
        self.doc = doc
        self.current = current
        self.selected = selected
        self._img_cache: dict[int, object] = {}
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        root.addLayout(left)

        g = QGroupBox("Cosa togliere")
        grid = QGridLayout(g)
        self.mode = QButtonGroup(self)
        self.r_margins = QRadioButton("Margini (mm):")
        self.r_auto = QRadioButton("Togli automaticamente i bordi bianchi")
        self.mode.addButton(self.r_margins)
        self.mode.addButton(self.r_auto)
        grid.addWidget(self.r_margins, 0, 0, 1, 4)
        self.spins = {}
        for k, (key, label) in enumerate((("top", "Sopra"), ("bottom", "Sotto"), ("left", "Sinistra"),
                                          ("right", "Destra"))):
            sp = QDoubleSpinBox(minimum=0, maximum=2000, decimals=1, suffix=" mm")
            self.spins[key] = sp
            grid.addWidget(QLabel(label + ":"), 1 + k // 2, (k % 2) * 2)
            grid.addWidget(sp, 1 + k // 2, (k % 2) * 2 + 1)
        self.same = QCheckBox("Uguali su tutti i lati")
        grid.addWidget(self.same, 3, 0, 1, 4)
        grid.addWidget(self.r_auto, 4, 0, 1, 4)
        self.padding = QDoubleSpinBox(minimum=0, maximum=100, value=5, decimals=1, suffix=" mm")
        grid.addWidget(QLabel("Margine di sicurezza:"), 5, 0, 1, 2)
        grid.addWidget(self.padding, 5, 2, 1, 2)
        left.addWidget(g)

        g = QGroupBox("Pagine")
        grid = QGridLayout(g)
        self.scope = QButtonGroup(self)
        self.p_current = QRadioButton(f"Questa pagina ({current + 1})")
        self.p_all = QRadioButton(f"Tutte ({doc.page_count})")
        self.p_selected = QRadioButton(f"Selezionate nelle miniature ({len(selected)})")
        self.p_selected.setEnabled(len(selected) > 1)
        self.p_range = QRadioButton("Pagine:")
        self.range_edit = QLineEdit()
        self.range_edit.setPlaceholderText("es. 1-3, 5")
        for k, r in enumerate((self.p_current, self.p_all, self.p_selected)):
            self.scope.addButton(r)
            grid.addWidget(r, k, 0, 1, 2)
        self.scope.addButton(self.p_range)
        grid.addWidget(self.p_range, 3, 0)
        grid.addWidget(self.range_edit, 3, 1)
        self.error = QLabel()
        self.error.setStyleSheet("color:#b00020")
        self.error.setWordWrap(True)
        grid.addWidget(self.error, 4, 0, 1, 2)
        left.addWidget(g)
        note = QLabel("<small>Il ritaglio nasconde ciò che sta fuori dal riquadro (stampa, vista ed "
                      "esportazione), come in Acrobat; si può sempre ripristinare con "
                      "<i>Pagine → Annulla ritaglio</i>.</small>")
        note.setWordWrap(True)
        left.addWidget(note)
        left.addStretch()
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setText("Ritaglia")
        box.button(QDialogButtonBox.Cancel).setText("Annulla")
        box.accepted.connect(self._accept)
        box.rejected.connect(self.reject)
        left.addWidget(box)
        self.ok_btn = box.button(QDialogButtonBox.Ok)

        right = QVBoxLayout()
        root.addLayout(right, 1)
        right.addWidget(QLabel("<b>Anteprima</b> (la parte scura verrà tolta)"))
        self.preview = CropPreview()
        right.addWidget(self.preview, 1)
        self.info = QLabel()
        right.addWidget(self.info)

        # Valori iniziali (es. dal riquadro disegnato con lo strumento Ritaglia)
        if margins_mm:
            for key, v in zip(("top", "right", "bottom", "left"), margins_mm):
                self.spins[key].setValue(round(v, 1))
            self.r_margins.setChecked(True)
        else:
            for sp in self.spins.values():
                sp.setValue(10)
            self.same.setChecked(True)
            self.r_margins.setChecked(True)
        (self.p_selected if len(selected) > 1 else self.p_current).setChecked(True)

        for sp in self.spins.values():
            sp.valueChanged.connect(self._margin_changed)
        self.same.toggled.connect(self._margin_changed)
        self.padding.valueChanged.connect(lambda _v: self._select(self.r_auto))
        for group in (self.mode, self.scope):
            group.buttonToggled.connect(lambda _b, on: on and self._refresh())
        self.range_edit.textEdited.connect(lambda _t: self._select(self.p_range))
        self._refresh()

    # ------------------------------------------------------------------ stato
    def _select(self, radio) -> None:
        if radio.isChecked():
            self._refresh()
        else:
            radio.setChecked(True)

    def _margin_changed(self, *_a) -> None:
        if self.same.isChecked():
            sender = self.sender()
            v = sender.value() if isinstance(sender, QDoubleSpinBox) else self.spins["top"].value()
            for sp in self.spins.values():
                sp.blockSignals(True)
                sp.setValue(v)
                sp.blockSignals(False)
        self._select(self.r_margins)

    def margins(self) -> tuple[float, float, float, float]:
        return tuple(self.spins[k].value() for k in ("top", "right", "bottom", "left"))

    @property
    def auto(self) -> bool:
        return self.r_auto.isChecked()

    def pages(self) -> list[int]:
        if self.p_all.isChecked():
            return list(range(self.doc.page_count))
        if self.p_selected.isChecked():
            return sorted(set(self.selected))
        if self.p_range.isChecked():
            return [p for a, b in parse_page_ranges(self.range_edit.text(), self.doc.page_count)
                    for p in range(a, b + 1)]
        return [self.current]

    def crop_rect(self, index: int) -> pymupdf.Rect | None:
        """Riquadro che resterà visibile, nelle coordinate della pagina mostrata."""
        page = self.doc.page(index)
        if self.auto:
            box = self.doc.content_bbox(index)
            if box is None:
                return None
            pad = self.padding.value() * MM
            return (box + (-pad, -pad, pad, pad)) & page.rect
        top, right, bottom, left = (m * MM for m in self.margins())
        r = page.rect
        return pymupdf.Rect(r.x0 + left, r.y0 + top, r.x1 - right, r.y1 - bottom)

    def _refresh(self) -> None:
        self.padding.setEnabled(self.auto)
        try:
            pages = self.pages()
            self.error.setText("" if pages else "Nessuna pagina selezionata")
        except ValueError as exc:
            pages = []
            self.error.setText(str(exc) if self.range_edit.text().strip() else "Indica le pagine, es. 1-3, 5")
        shown = pages[0] if pages else self.current
        page = self.doc.page(shown)
        if shown not in self._img_cache:
            from .viewer import pixmap_to_qimage
            self._img_cache[shown] = pixmap_to_qimage(page.get_pixmap(dpi=50, annots=True, alpha=False))
        crop = self.crop_rect(shown)
        valid = crop is not None and not crop.is_empty and crop.width >= 20 and crop.height >= 20
        self.preview.set_page(self._img_cache[shown], page.rect, crop if valid else None)
        if valid:
            self.info.setText(f"Pagina {shown + 1}: da {page.rect.width / MM:.0f} × {page.rect.height / MM:.0f} mm "
                              f"a {crop.width / MM:.0f} × {crop.height / MM:.0f} mm"
                              + (f" — {len(pages)} pagine" if len(pages) > 1 else ""))
        elif crop is None and self.auto:
            self.info.setText(f"Pagina {shown + 1}: vuota, non verrà ritagliata")
        else:
            self.info.setText("I margini sono troppo grandi per la pagina")
        self.ok_btn.setEnabled(bool(pages) and (valid or (self.auto and crop is None and len(pages) > 1)))

    def _accept(self) -> None:
        self.accept()
