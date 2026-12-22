"""PPTX to PDF with LibreOffice, and PDF to images for the visual review."""

import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

FONTS = Path(__file__).parent / "fonts"  # Assistant, so the PDF looks the same without installing it
CANDIDATES = ("soffice", "libreoffice", "/Applications/LibreOffice.app/Contents/MacOS/soffice")


class ExportError(RuntimeError):
    pass


def find_soffice() -> str | None:
    return next((found for name in CANDIDATES if (found := shutil.which(name))), None)


def to_pdf(pptx: Path, pdf: Path, timeout: float = 180) -> dict:
    """Export and verify: the PDF is new, readable and has one page per slide."""
    import pypdfium2
    from pptx import Presentation

    soffice = find_soffice()
    if soffice is None:
        raise ExportError("LibreOffice was not found")
    with tempfile.TemporaryDirectory(prefix="export-") as folder:
        shutil.copytree(FONTS, Path(folder) / "profile" / "user" / "fonts")
        profile = (Path(folder) / "profile").as_uri()
        command = [soffice, f"-env:UserInstallation={profile}", "--headless", "--convert-to", "pdf", "--outdir", folder, str(pptx)]
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired as error:
            raise ExportError(f"LibreOffice did not finish in {timeout:g} seconds") from error
        made = Path(folder) / f"{pptx.stem}.pdf"
        if done.returncode != 0 or not made.is_file():
            raise ExportError(f"LibreOffice failed: {(done.stderr or done.stdout).strip()[:300]}")
        document = pypdfium2.PdfDocument(made)
        pages = len(document)
        document.close()
        slides = len(Presentation(str(pptx)).slides)
        if pages != slides:
            raise ExportError(f"the PDF has {pages} pages and the deck has {slides} slides")
        pdf.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(made, pdf)
    return {"pages": pages, "pptx_sha256": hashlib.sha256(pptx.read_bytes()).hexdigest()}


def to_images(pdf: Path, folder: Path, scale: float = 1.4) -> list[Path]:
    import pypdfium2

    folder.mkdir(parents=True, exist_ok=True)
    document, images = pypdfium2.PdfDocument(pdf), []
    for index in range(len(document)):
        path = folder / f"slide_{index + 1:02d}.png"
        document[index].render(scale=scale).to_pil().save(path, optimize=True)
        images.append(path)
    document.close()
    return images
