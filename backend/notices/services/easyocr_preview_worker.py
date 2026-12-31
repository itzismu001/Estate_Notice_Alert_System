"""Run EasyOCR in the separate Python environment; emit only preview JSON."""

import argparse
from contextlib import redirect_stdout
import json
import sys
import time


def run(image, model_dir):
    # Some model initialization messages are printed to stdout. Keep the
    # machine-readable output channel separate from diagnostic messages.
    with redirect_stdout(sys.stderr):
        import easyocr

        reader = easyocr.Reader(
            ["kn", "en"],
            gpu=False,
            model_storage_directory=model_dir,
            download_enabled=False,
        )
        start = time.perf_counter()
        results = reader.readtext(image, detail=1, paragraph=False)
        elapsed = round(time.perf_counter() - start, 3)

    if len(results) > 2000:
        raise ValueError("Too many OCR regions.")
    regions = []
    for bbox, text, confidence in results:
        regions.append({
            "bbox": [[float(x), float(y)] for x, y in bbox],
            "text": str(text),
            "confidence": float(confidence),
        })
    return {
        "engine": "easyocr",
        "regions": regions,
        "recognition_seconds": elapsed,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--model-dir", required=True)
    options = parser.parse_args()
    print(json.dumps(run(options.image, options.model_dir), ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
