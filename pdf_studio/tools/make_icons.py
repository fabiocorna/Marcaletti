"""Genera le icone dei file per Windows (assets/pdf_doc.ico, assets/p7m_doc.ico).

Uso: python tools/make_icons.py  (richiede Pillow per salvare gli .ico a più dimensioni)
"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from pdfstudio.icons import document_image  # noqa: E402

SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)


def to_pil(qimg) -> Image.Image:
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    qimg.save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA")


def main() -> None:
    app = QApplication.instance() or QApplication([])  # noqa: F841 (serve per i font)
    assets = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
    for kind in ("pdf", "p7m"):
        # Ogni dimensione disegnata a parte: le icone piccole restano nitide
        images = [to_pil(document_image(kind, s)) for s in SIZES]
        out = os.path.join(assets, f"{kind}_doc.ico")
        images[-1].save(out, format="ICO", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
        images[-1].save(os.path.join(assets, f"{kind}_doc.png"))
        print(out)


if __name__ == "__main__":
    main()
