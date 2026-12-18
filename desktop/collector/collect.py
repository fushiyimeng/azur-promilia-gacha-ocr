"""Desktop app entry point. Each run writes only to its own directory."""

import argparse
import ctypes
import json
import multiprocessing
import os
from pathlib import Path


def configure_ocr(run_directory):
    models = Path(__file__).resolve().parents[1] / "models" / "official_models"
    for suffix in ("det", "rec"):
        model = models / f"PP-OCRv5_mobile_{suffix}"
        if (model / "inference.yml").is_file():
            os.environ[f"AZUR_OCR_{suffix.upper()}_DIR"] = str(model)
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(run_directory.parent.parent / "ocr-cache")
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    os.environ.setdefault("PADDLE_PDX_MODEL_SOURCE", "bos")


def run():
    args = argparse.ArgumentParser()
    args.add_argument("run_directory", type=Path)
    args.add_argument("--check-ocr", action="store_true")
    options = args.parse_args()
    run_directory = options.run_directory.resolve()
    os.environ["AZUR_CAPTURE_RUN_DIR"] = str(run_directory)
    ctypes.windll.user32.SetProcessDPIAware()
    configure_ocr(run_directory)

    from main import main, configure_capture
    from ocr_check import get_ocr

    if options.check_ocr:
        get_ocr()
    else:
        with (run_directory / "request.json").open(encoding="utf-8-sig") as source:
            configure_capture(json.load(source))
        main()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    run()
