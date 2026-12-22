"""Desktop app entry point. Each run writes only to its own directory."""

import argparse
import json
import multiprocessing
import os
import sys
import traceback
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


def capture(run_directory, *, keep_ocr=False):
    from main import main, configure_capture

    with (run_directory / "request.json").open(encoding="utf-8-sig") as source:
        configure_capture(json.load(source))
    main(run_directory, keep_ocr=keep_ocr)


def serve():
    """One capture at a time; a failed request does not end the session."""
    from main import CaptureCancelled
    from ocr_check import start_warmup

    start_warmup()

    for line in sys.stdin:
        try:
            run_directory = Path(json.loads(line)).resolve()
            capture(run_directory, keep_ocr=True)
        except CaptureCancelled:
            code = 2
        except SystemExit as error:
            code = error.code or 0
        except Exception:
            traceback.print_exc()
            code = 1
        else:
            code = 0
        print(f"AZUR_CAPTURE_FINISHED {code}", flush=True)


def run():
    args = argparse.ArgumentParser()
    args.add_argument("run_directory", type=Path)
    args.add_argument("--check-ocr", action="store_true")
    args.add_argument("--keep-ocr", action="store_true")
    options = args.parse_args()
    run_directory = options.run_directory.resolve()
    os.chdir(Path(__file__).resolve().parent)
    os.environ["AZUR_CAPTURE_RUN_DIR"] = str(run_directory)
    from game_window import enable_dpi_awareness
    enable_dpi_awareness()
    configure_ocr(run_directory)

    if options.check_ocr:
        from ocr_check import get_ocr
        get_ocr()
    elif options.keep_ocr:
        serve()
    else:
        from main import CaptureCancelled
        try:
            capture(run_directory)
        except CaptureCancelled:
            raise SystemExit(2)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    run()
