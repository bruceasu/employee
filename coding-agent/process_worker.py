"""Command-line entry point for the AIW Python worker."""

import os
from pathlib import Path
import sys

from dotenv import load_dotenv

from aiw_worker.worker.process_worker import main


def load_worker_env():
    load_dotenv(Path(__file__).with_name(".env"), override=False, interpolate=False, encoding="utf-8-sig")


if __name__ == "__main__":
    load_worker_env()
    if "--local-defaults" in sys.argv[1:]:
        os.environ.setdefault("AIW_WORKER_ID", "coding-python-01")
        os.environ.setdefault("AIW_HANDOFF_STORE_ID", "aiw-local")
        os.environ.setdefault("AIW_WORKER_SCOPE", "workflow")
        if os.name == "nt":
            os.environ.setdefault("AIW_WORKSPACE", r"D:\temp\data\plan-locations")
    raise SystemExit(main())
