"""Run a single text turn for the General Agent using the local Codex login."""
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from threading import Event, Thread
from time import monotonic
import tomllib
from types import SimpleNamespace

from aiw_model.codex import run_turn


class Attempt:
    def __init__(self, timeout_ms):
        self.deadline = monotonic() + timeout_ms / 1000
        self.cancelled = Event()
        self.resource_uncertain = False
        self.evidence = SimpleNamespace(record=lambda *args, **kwargs: None)

    def remaining(self):
        return max(0, self.deadline - monotonic())

    def check(self):
        if self.cancelled.is_set():
            raise RuntimeError("CODEX_CANCELLED")
        if not self.remaining():
            raise RuntimeError("CODEX_TIMEOUT")

    def add_cancel_callback(self, _callback):
        # The stdio adapter checks Attempt.check while waiting for RPC and events.
        pass

    def remove_cancel_callback(self, _callback):
        pass


def main():
    attempt = None
    try:
        data = json.loads(sys.stdin.buffer.readline(16 * 1024 * 1024))
        attempt = Attempt(data["timeoutMs"])

        def wait_for_parent():
            os.read(0, 1)
            attempt.cancelled.set()

        Thread(target=wait_for_parent, daemon=True).start()
        codex_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
        config_path = codex_home / "config.toml"
        try:
            with config_path.open("rb") as config:
                servers = tuple(tomllib.load(config).get("mcp_servers", {}))
        except FileNotFoundError:
            servers = ()
        with tempfile.TemporaryDirectory(prefix="aiw-general-codex-") as directory:
            request = SimpleNamespace(
                attempt=attempt, executable=None, workspace=str(Path(directory).resolve()),
                credential_provider=None, approval_mode="never", service_tier="default",
                model=data["model"], reasoning_effort=data["effort"], instruction=data["prompt"],
                model_only=True, require_chatgpt=True, disable_mcp_servers=servers,
            )
            output = run_turn(request, lambda *_: None, check_only=data["checkOnly"])
        response = {"text": output}
    except Exception as error:
        code = str(error).split(":", 1)[0]
        if not re.fullmatch(r"(?:CODEX|PROCESS_TREE|AI_PREFERENCES)_[A-Z0-9_]+", code):
            code = "CODEX_BRIDGE_FAILED"
        response = {"error": code, "cleanupUnknown": bool(attempt and attempt.resource_uncertain)}
    print(json.dumps(response), flush=True)


if __name__ == "__main__":
    main()
