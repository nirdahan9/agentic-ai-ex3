"""Build and check a deck from an existing outline. No LLM, no API key, no cost.

    .venv/bin/python rebuild.py --spec final/outline.json --out rebuilt
    .venv/bin/python rebuild.py --spec final/outline.json --out rebuilt --pdf --images
"""

import argparse
import sys
from pathlib import Path

from deckgen.builder import build_deck
from deckgen.export import ExportError, to_images, to_pdf

ROOT = Path(__file__).resolve().parent


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and check a deck from an existing outline, without an LLM.")
    parser.add_argument("--spec", required=True, help="outline JSON, relative to this folder")
    parser.add_argument("--out", default="rebuilt", help="output folder, relative to this folder")
    parser.add_argument("--name", default="deck.pptx", help="output file name; a version number is added")
    parser.add_argument("--pdf", action="store_true", help="also export a PDF (needs LibreOffice)")
    parser.add_argument("--images", action="store_true", help="also render the PDF pages to PNG")
    parser.add_argument("--sample", action="store_true", help="small test sample: skip the coverage checks")
    args = parser.parse_args()

    result = build_deck(args.spec, args.name, ROOT, args.out, ROOT / "workspace", coverage=not args.sample)
    for check in result.get("checks", []):
        note = f"  ({check['info']})" if check["info"] else ""
        print(f"{'PASS' if check['passed'] else 'FAIL'}  {check['group']}.{check['name']}{note}")
    if args.sample:
        print("SKIP  coverage (test sample)")
    for problem in result["failed"]:
        print(f"  - {problem}")
    print(f"status: {result['status']}  slides: {result['slide_count']}  file: {result['path']}")
    if result["path"] and (args.pdf or args.images):
        pptx = ROOT / result["path"]
        try:
            info = to_pdf(pptx, pptx.with_suffix(".pdf"))
            print(f"pdf: {info['pages']} pages")
            if args.images:
                print(f"images: {len(to_images(pptx.with_suffix('.pdf'), pptx.with_suffix('')))}")
        except ExportError as error:
            print(f"export failed: {error}")
            return 1
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
