import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pdfstudio import icons


def test_kind_for_path():
    assert icons.kind_for_path(r"C:\Pratiche\relazione.pdf.p7m") == "p7m"
    assert icons.kind_for_path("fattura.xml.P7M") == "p7m"
    assert icons.kind_for_path("tavola.pdf") == "pdf"


def test_icons_differ_at_every_size():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    for size in (16, 32, 256):
        a, b = icons.document_image("pdf", size), icons.document_image("p7m", size)
        assert a.size() == b.size() and a != b
    assert not icons.document_icon("p7m").isNull()


def test_ico_files_are_present():
    assets = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets")
    for name in ("pdf_doc.ico", "p7m_doc.ico"):
        assert os.path.getsize(os.path.join(assets, name)) > 1000
