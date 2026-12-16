"""Private, bounded projection of attempt evidence into stable agent lifecycle events."""
from __future__ import annotations

import json
import os
import re
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path


SCHEMA_VERSION = 1
MAX_BYTES = 1024 * 1024
MAX_EVENTS = 20_000
_CODE = re.compile(r"^[A-Z0-9_]{1,96}$")
_NAME = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")


def _int(value):
    return value if type(value) is int and value >= 0 else None


def _metadata(values):
    result = {}
    for key in ("toolName", "tool", "purpose", "phase", "runtime", "model", "provider", "protocol",
                "usageSource", "requestScope", "sideEffect", "status", "verdict"):
        value = values.get(key)
        if isinstance(value, str) and _NAME.fullmatch(value):
            result["toolName" if key == "tool" else key] = value
    code = values.get("code")
    if isinstance(code, str) and _CODE.fullmatch(code):
        result["code"] = code
    for key in ("durationMs", "inputBytes", "outputBytes", "inputTokens", "outputTokens", "cachedTokens",
                "estimatedInputTokens", "inputTokenLimit", "count"):
        value = _int(values.get(key))
        if value is not None:
            result[key] = value
    for key in ("usageKnown", "complete", "truncated", "changed"):
        value = values.get(key)
        if type(value) is bool:
            result[key] = value
    digest = values.get("digest")
    if isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest):
        result["digest"] = digest
    return result


def _normalized(attempt_id, sequence, source, values, request_id):
    event = scope = outcome = None
    call_id = values.get("callId") if isinstance(values.get("callId"), str) else None
    operation_id = values.get("operation") if isinstance(values.get("operation"), str) else None
    if source == "attempt-started":
        scope, event, outcome = "attempt", "started", "started"
    elif source == "attempt-terminal":
        scope, event = "attempt", "completed"
        outcome = "success" if values.get("status") == "ready-to-report" else "yielded" if values.get("status") == "waiting-input" else "failed"
    elif source == "model-request":
        scope = "model-request"
        request_id += 1
        if values.get("status") == "error":
            event, outcome = "failed", "failed"
        else:
            event, outcome = "started", "started"
    elif source == "model-terminal":
        status = values.get("status")
        scope = "model-request"
        event = "completed" if status == "completed" else "failed" if status == "error" else "unknown"
        outcome = "success" if status == "completed" else "failed" if status == "error" else "unknown"
    elif source == "tool-proposed":
        scope, event, outcome = "tool-call", "proposed", "proposed"
    elif source == "tool-started":
        scope, event, outcome = "tool-call", "started", "started"
    elif source == "tool-terminal":
        scope = "tool-call"
        if values.get("status") == "ok":
            event, outcome = "completed", "success"
        elif values.get("sideEffect") == "unknown":
            event, outcome = "unknown", "unknown"
        else:
            event, outcome = "failed", "failed"
    elif source == "guard-intent":
        scope, event, outcome = "workspace-operation", "proposed", "proposed"
    elif source == "guard-start":
        scope, event, outcome = "workspace-operation", "started", "started"
    elif source == "guard-finished":
        scope = "workspace-operation"
        status = values.get("status")
        event = "completed" if status == "succeeded" else "unknown" if status == "unknown" else "failed"
        outcome = "success" if status == "succeeded" else "unknown" if status == "unknown" else "failed"
    elif source == "validation-passed":
        scope, event, outcome = "validation", "completed", "success"
    elif source == "validation-failed":
        scope, event, outcome = "validation", "failed", "failed"
    else:
        return None, request_id
    value = {
        "schemaVersion": SCHEMA_VERSION,
        "attemptId": attempt_id,
        "sequence": sequence,
        "scope": scope,
        "event": event,
        "occurredAt": datetime.now(timezone.utc).isoformat(),
        "outcome": outcome,
        "metadata": _metadata(values),
    }
    if call_id:
        value["callId"] = call_id
    if operation_id:
        value["operationId"] = operation_id
    if source == "model-request":
        value["requestId"] = f"request-{request_id}"
    return value, request_id


class AgentEventRecorder:
    """Write only normalized metadata; trace failure never changes task execution."""

    def __init__(self, directory: Path, attempt_id: str, runtime: str, *, max_bytes=MAX_BYTES, max_events=MAX_EVENTS):
        self.path = directory / "agent-events.jsonl"
        self.attempt_id = attempt_id
        self.runtime = runtime
        self.max_bytes = max_bytes
        self.max_events = max_events
        self.bytes = 0
        self.sequence = 0
        self.request_id = 0
        self.pending_requests = deque()
        self.dropped = 0
        self.disabled = False
        self.closed = False
        self.lock = threading.RLock()
        self._fd = None

    def observe(self, source, values):
        with self.lock:
            if self.disabled or self.closed:
                return
            try:
                event, request_id = _normalized(self.attempt_id, self.sequence + 1, source, values, self.request_id)
                if event is None:
                    return
                if source == "model-request" and event["event"] == "started":
                    self.pending_requests.append(request_id)
                elif source == "model-terminal" and self.pending_requests:
                    event["requestId"] = f"request-{self.pending_requests.popleft()}"
                event["runtime"] = self.runtime
                raw = (json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
                if self.sequence >= self.max_events or self.bytes + len(raw) > self.max_bytes:
                    self.dropped += 1
                    self.disabled = True
                    self.close()
                    return
                if self._fd is None:
                    self._fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_APPEND | os.O_WRONLY, 0o600)
                with os.fdopen(os.dup(self._fd), "ab") as stream:
                    stream.write(raw)
                self.bytes += len(raw)
                self.sequence += 1
                self.request_id = request_id
                if source == "attempt-terminal":
                    self.close()
            except Exception:
                self.dropped += 1
                self.disabled = True
                self.close()

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            if self._fd is not None:
                try:
                    os.close(self._fd)
                except OSError:
                    pass
                self._fd = None
