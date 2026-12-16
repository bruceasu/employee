"""Validate lifecycle invariants in a private normalized agent-event trace."""
from __future__ import annotations

import json
from pathlib import Path


SCOPES = {"attempt", "model-request", "tool-call", "workspace-operation", "validation"}
OUTCOMES = {"started", "success", "failed", "unknown", "yielded", "proposed"}
TERMINAL = {"completed", "failed", "unknown"}


class ContractError(ValueError):
    pass


def check_trace(path: Path, *, require_terminal=True):
    events = []
    try:
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.strip():
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise ContractError(f"line {line_number}: event must be an object")
                events.append(value)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ContractError("event trace is missing or malformed") from error
    if not events:
        raise ContractError("event trace is empty")

    errors, warnings = [], []
    attempt_id = events[0].get("attemptId")
    if not isinstance(attempt_id, str) or not attempt_id:
        errors.append("attemptId is missing")
    starts, terminals = [], []
    calls, operations, requests = {}, {}, {}
    for expected_sequence, event in enumerate(events, 1):
        prefix = f"event {expected_sequence}"
        if event.get("schemaVersion") != 1 or event.get("attemptId") != attempt_id:
            errors.append(f"{prefix}: schema or attempt identity mismatch")
        if event.get("sequence") != expected_sequence:
            errors.append(f"{prefix}: sequence is not contiguous and monotonic")
        if event.get("scope") not in SCOPES or event.get("outcome") not in OUTCOMES:
            errors.append(f"{prefix}: invalid scope or outcome")
        scope, kind, outcome = event.get("scope"), event.get("event"), event.get("outcome")
        metadata = event.get("metadata")
        if not isinstance(metadata, dict):
            errors.append(f"{prefix}: metadata must be an object")
            metadata = {}
        if scope == "attempt":
            if kind == "started":
                starts.append(expected_sequence)
            elif kind == "completed":
                terminals.append(expected_sequence)
            else:
                errors.append(f"{prefix}: invalid attempt event")
        elif scope == "model-request":
            request_id = event.get("requestId")
            if not isinstance(request_id, str):
                if kind in TERMINAL:
                    warnings.append(f"{prefix}: backend terminal event has no correlatable requestId")
                else:
                    errors.append(f"{prefix}: model request lacks requestId")
                continue
            if kind == "started":
                requests.setdefault(request_id, []).append("started")
            elif kind in TERMINAL:
                requests.setdefault(request_id, []).append(kind)
            else:
                errors.append(f"{prefix}: invalid model-request event")
        elif scope == "tool-call":
            call_id = event.get("callId")
            if not isinstance(call_id, str):
                errors.append(f"{prefix}: tool event lacks callId")
                continue
            calls.setdefault(call_id, []).append((kind, outcome))
        elif scope == "workspace-operation":
            operation_id = event.get("operationId")
            if not isinstance(operation_id, str):
                errors.append(f"{prefix}: workspace operation lacks operationId")
                continue
            operations.setdefault(operation_id, []).append((kind, outcome))
        elif scope == "validation":
            if kind not in {"completed", "failed"}:
                errors.append(f"{prefix}: invalid validation event")

    if len(starts) != 1:
        errors.append("attempt must have exactly one started event")
    if require_terminal and len(terminals) != 1:
        errors.append("attempt must have exactly one terminal event")
    if terminals and terminals[0] != len(events):
        errors.append("attempt terminal event must be last")
    for label, groups in (("model request", requests), ("tool call", calls), ("workspace operation", operations)):
        for identity, rows in groups.items():
            started = [row for row in rows if row == "started" or row[0] == "started"]
            ended = [row for row in rows if row in TERMINAL or row[0] in TERMINAL]
            if len(started) > 1:
                errors.append(f"{label} {identity} started more than once")
            if len(ended) > 1:
                errors.append(f"{label} {identity} has multiple terminal events")
            if ended and not started:
                errors.append(f"{label} {identity} has a terminal event without a start")
            if started and not ended:
                warnings.append(f"{label} {identity} has no observed terminal outcome")
    return {"events": len(events), "errors": errors, "warnings": warnings, "valid": not errors}
