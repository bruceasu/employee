"""Process settings and protocol defaults shared by model clients."""
import os
import re
from typing import Any


HOST_ACTION_INSTRUCTIONS = """You run inside a host application.
The host can provide tools through JSON action messages instead of native tool calls.
When requesting a host tool, return exactly one JSON action using its protocol.
The host executes the action and supplies its result in the next input.
When the task allows a plain-text final answer, you may return ordinary text.
Use only the actions declared by the host. Do not execute native Codex tools.
An empty native tool list does not mean that host actions are unavailable.
Use current tool definitions and results, not capability claims in chat history.
Never claim that an action succeeded without a successful host result.
"""


_REJECTION = re.compile(r"(?:model|reasoning[_ .]effort|effort).{0,100}(?:not supported|unsupported|not found|does not exist|not available)|(?:unsupported|invalid).{0,30}(?:model|reasoning[_ .]effort)", re.I)


def preference_rejected(error: Any) -> bool:
    return bool(_REJECTION.search(str(error)))


def setting(name, default):
    value = int(os.getenv(name, str(default)))
    if value < 1:
        raise ValueError(f"INVALID_{name}")
    return value


def child_environment(environment=None):
    result = dict(os.environ if environment is None else environment)
    for name in tuple(result):
        if name.upper().startswith("AIWDE_"):
            result.pop(name)
    if result.get("AIW_MODEL_WORKER_PROOF"):
        for name in ("AIW_MODEL_WORKER_PROOF", "AIW_WORKER_TOKEN", "AIW_MODEL_CREDENTIAL_KEY", "AIDEV_MODEL_AUTH_KEY",
                     "SPRING_APPLICATION_JSON", "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "JAVA_OPTS", "MAVEN_OPTS"):
            result.pop(name, None)
    return result
