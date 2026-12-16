"""Command-line entry point for the AIW Python worker."""

from aiw_worker.worker.process_worker import main


if __name__ == "__main__":
    raise SystemExit(main())
