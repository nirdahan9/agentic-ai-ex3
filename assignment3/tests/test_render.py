"""Compare the layout estimate with a real LibreOffice rendering. Skipped when LibreOffice is not installed."""

import pypdfium2
import pytest
from conftest import SAMPLE
from pptx import Presentation
from pptx.util import Emu

from deckgen.builder import build_deck
from deckgen.checks import _height
from deckgen.export import find_soffice, to_images, to_pdf

pytestmark = pytest.mark.skipif(find_soffice() is None, reason="LibreOffice is not installed")


def test_rendered_text_stays_inside_the_code_panels(workspace, write_spec, tmp_path):
    result = build_deck(write_spec(SAMPLE), "sample.pptx", workspace, "runs", coverage=False)
    pptx = workspace / result["path"]
    pdf = tmp_path / "sample.pdf"
    assert to_pdf(pptx, pdf)["pages"] == len(SAMPLE["slides"])

    number = next(i for i, slide in enumerate(SAMPLE["slides"]) if slide["kind"] == "code")
    page = pypdfium2.PdfDocument(pdf)[number]
    text = page.get_textpage()
    panel = next(s for s in Presentation(str(pptx)).slides[number].shapes if s.name == "code-main")
    left, right = panel.left.pt, Emu(panel.left + panel.width).pt
    top, bottom = page.get_height() - panel.top.pt, page.get_height() - Emu(panel.top + panel.height).pt

    boxes = [text.get_charbox(i) for i in range(text.count_chars()) if text.get_text_range(i, 1).strip()]
    inside = [box for box in boxes if left <= box[0] <= right and box[3] <= top]
    lowest = min(box[1] for box in inside if box[1] > page.get_height() - 6.9 * 72)
    assert lowest >= bottom, "the last code line is drawn below its panel"

    lines = SAMPLE["slides"][number]["content"]["code"].split("\n")
    size = panel.text_frame.paragraphs[0].runs[0].font.size.pt
    drawn = top - lowest
    estimated = _height(panel.text_frame.paragraphs, 10_000)
    assert abs(drawn - estimated - panel.text_frame.margin_top.pt) < size, (drawn, estimated, len(lines))


def test_images_are_made_for_every_page(workspace, write_spec, tmp_path):
    result = build_deck(write_spec(SAMPLE), "sample.pptx", workspace, "runs", coverage=False)
    to_pdf(workspace / result["path"], tmp_path / "s.pdf")
    images = to_images(tmp_path / "s.pdf", tmp_path / "images", scale=0.3)
    assert len(images) == len(SAMPLE["slides"]) and all(path.stat().st_size > 0 for path in images)


def test_the_pdf_uses_the_font_of_the_deck(workspace, write_spec, tmp_path):
    result = build_deck(write_spec(SAMPLE), "sample.pptx", workspace, "runs", coverage=False)
    to_pdf(workspace / result["path"], tmp_path / "s.pdf")
    content = (tmp_path / "s.pdf").read_bytes()
    assert b"+Assistant-Regular" in content and b"+Assistant-Bold" in content and b"Arial" not in content
