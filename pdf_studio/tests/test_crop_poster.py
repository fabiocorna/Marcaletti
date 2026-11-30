import os

import pymupdf
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pdfstudio import print_dialog as P
from pdfstudio.document import PdfDocument

MM = 72 / 25.4


def drawing(pages=2, w=1191, h=842):
    d = PdfDocument.new(pages=pages, width=w, height=h)
    for i in range(pages):
        p = d.page(i)
        p.draw_rect(pymupdf.Rect(250, 180, 950, 640), color=(0, 0, 0.6), width=2)
        p.insert_text((300, 230), f"Tavola {i + 1}", fontsize=22)
    return d


# ------------------------------------------------------------------ ritaglio
def test_auto_crop_removes_white_borders():
    d = drawing()
    assert d.content_bbox(0).contains(pymupdf.Rect(251, 181, 949, 639))
    assert d.crop_pages([0, 1], auto=True, padding_mm=5) == 2
    r = d.page(0).rect
    assert r.width == pytest.approx(700 + 10 * MM, abs=3) and r.height == pytest.approx(460 + 10 * MM, abs=3)
    assert "Tavola 1" in d.page(0).get_text()  # il contenuto resta visibile
    d.undo()
    assert d.page(0).rect.width == 1191


def test_margin_crop_twice_and_rotated():
    d = drawing(pages=1)
    d.crop_pages([0], margins_mm=(10, 20, 10, 20))
    first = d.page(0).rect
    assert first.width == pytest.approx(1191 - 40 * MM, abs=0.5)
    d.crop_pages([0], margins_mm=(10, 0, 0, 0))  # secondo ritaglio, sulla pagina già ritagliata
    assert d.page(0).rect.height == pytest.approx(first.height - 10 * MM, abs=0.5)
    d.uncrop_pages([0])
    assert d.page(0).rect == pymupdf.Rect(0, 0, 1191, 842)
    d.page(0).set_rotation(90)
    d.crop_pages([0], margins_mm=(20, 0, 0, 0))  # «sopra» si riferisce alla pagina come si vede
    assert d.page(0).rect.height == pytest.approx(1191 - 20 * MM, abs=0.5)
    assert d.page(0).rect.width == pytest.approx(842, abs=0.5)


def test_crop_too_large_is_refused():
    d = drawing(pages=1)
    with pytest.raises(ValueError):
        d.crop_pages([0], margins_mm=(200, 0, 200, 0))
    assert not d.can_undo


def test_crop_dialog_preview():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from pdfstudio.crop_dialog import CropDialog
    d = drawing(pages=3)
    dlg = CropDialog(d, 1, [], margins_mm=(5, 5, 5, 5))
    assert dlg.pages() == [1] and dlg.margins() == (5, 5, 5, 5)
    dlg.r_auto.setChecked(True)
    dlg.p_all.setChecked(True)
    assert dlg.pages() == [0, 1, 2] and dlg.ok_btn.isEnabled()
    dlg.deleteLater()


# ------------------------------------------------------------------- poster
A4 = (10, 10, 575, 822)


@pytest.mark.parametrize("size,expected", [((1684, 2384), 9), ((2384, 3370), 18), ((1191, 842), 4), ((500, 700), 1)])
def test_poster_tiles_cover_page(size, expected):
    cols, rows, tiles = P.poster_tiles(*size, A4, 100, 10, auto_rotate=True)
    assert len(tiles) == expected == cols * rows
    union = pymupdf.Rect()
    for t in tiles:
        union |= t.page_clip()
        assert t.dst[2] <= A4[2] + 0.01 and t.dst[3] <= A4[3] + 0.01   # nessun foglio oltre l'area stampabile
    assert union == pymupdf.Rect(0, 0, *size)


def test_poster_overlap_and_scale():
    cols, rows, tiles = P.poster_tiles(1684, 2384, A4, 100, 10)
    assert tiles[0].overlap_y == pytest.approx(10 * MM)
    assert tiles[0].overlap_x >= 5 * MM          # ridotta al massimo a metà per risparmiare una colonna
    assert len(P.poster_tiles(1684, 2384, A4, 50, 10)[2]) < len(tiles)   # al 50% servono meno fogli


def test_poster_print_to_pdf(tmp_path):
    from PySide6.QtPrintSupport import QPrinter
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    d = drawing(pages=1, w=1684, h=2384)
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(str(tmp_path / "poster.pdf"))
    o = P.PrintOptions(sizing=P.POSTER)
    P.configure_printer(printer, o, "x")
    expected = P.count_sheets(d, [0], P.paper_geometry(printer), o)
    assert P.print_pages(d, [0], printer, o) == expected
    assert pymupdf.open(str(tmp_path / "poster.pdf")).page_count == expected
