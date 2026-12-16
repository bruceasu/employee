#!/usr/bin/env python3
"""Explicit coding-only entry point."""
import os
from process_worker import load_worker_env, main
if __name__ == "__main__":
    load_worker_env()
    os.environ["AIW_WORKER_SCOPE"] = "coding"
    raise SystemExit(main())
