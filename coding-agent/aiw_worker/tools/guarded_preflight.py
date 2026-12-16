"""Startup capability discovery. No Task/Attempt, model call, dependency installation or login."""
import os
import hashlib
import json
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
import tempfile
import time


class StartupScope:
    def __init__(self):
        self.deadline = time.monotonic() + 60
        self.resource_uncertain = False
        self.evidence = self
    def check(self):
        if self.remaining() <= 0: raise RuntimeError("GUARDED_STARTUP_TIMEOUT")
    def remaining(self): return max(0, self.deadline - time.monotonic())
    def record(self, _event, **_values): pass


def _protocol_properties(schema, name):
    """Resolve one unambiguous local public/v2 type, including local aliases/allOf."""
    definitions = schema.get("definitions", schema.get("$defs", {}))
    if not isinstance(definitions, dict): raise RuntimeError("CODEX_PROTOCOL_DEFINITIONS_INVALID")
    namespaces = [definitions]
    if isinstance(definitions.get("v2"), dict): namespaces.append(definitions["v2"])
    candidates = [namespace[name] for namespace in namespaces if name in namespace]
    if len(candidates) != 1: raise RuntimeError("CODEX_PROTOCOL_TYPE_MISSING_OR_AMBIGUOUS:" + name)

    def properties(node, seen=frozenset(), depth=0):
        if not isinstance(node, dict) or depth > 32: raise RuntimeError("CODEX_PROTOCOL_TYPE_INVALID")
        result = node.get("properties", {})
        if not isinstance(result, dict): raise RuntimeError("CODEX_PROTOCOL_PROPERTIES_INVALID")
        result = dict(result)
        reference = node.get("$ref")
        if reference is not None:
            if not isinstance(reference, str) or not reference.startswith("#/") or reference in seen:
                raise RuntimeError("CODEX_PROTOCOL_REFERENCE_UNSUPPORTED")
            target = schema
            for part in reference[2:].split("/"):
                key = part.replace("~1", "/").replace("~0", "~")
                if not isinstance(target, dict) or key not in target: raise RuntimeError("CODEX_PROTOCOL_REFERENCE_UNRESOLVED")
                target = target[key]
            result.update(properties(target, seen | {reference}, depth + 1))
        parents = node.get("allOf", [])
        if not isinstance(parents, list): raise RuntimeError("CODEX_PROTOCOL_COMPOSITION_UNSUPPORTED")
        for parent in parents: result.update(properties(parent, seen, depth + 1))
        return result

    return properties(candidates[0])


def protocol_capability(model=False, process_spawn=False):
    from aiw_worker.models.app_server_runtime import preflight
    with tempfile.TemporaryDirectory(prefix="aiw-guard-schema-") as directory:
        environment = {key: os.environ[key] for key in ("PATH", "PATHEXT", "SystemRoot", "WINDIR", "ComSpec") if key in os.environ}
        environment.update({"HOME": directory, "CODEX_HOME": directory})
        result = subprocess.run([preflight(), "app-server", "generate-json-schema", "--experimental", "--out", directory],
                                env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        file = Path(directory) / "codex_app_server_protocol.schemas.json"
        if result.returncode or not file.is_file() or file.stat().st_size > 32 * 1024 * 1024: raise RuntimeError("CODEX_PROTOCOL_METADATA_UNAVAILABLE")
        raw = file.read_bytes();schema = json.loads(raw)
        if process_spawn:
            required = {"ProcessSpawnParams": {"command", "processHandle", "cwd", "streamStdoutStderr", "outputBytesCap", "timeoutMs", "env"}}
        else:
            required = {"CommandExecParams": {"command", "permissionProfile", "timeoutMs", "outputBytesCap", "processId"}}
        if model:
            required.update({"ThreadStartParams": {"dynamicTools", "permissions", "runtimeWorkspaceRoots", "ephemeral"},
                             "TurnInterruptParams": {"threadId", "turnId"},
                             "ExperimentalFeatureListParams": {"threadId", "limit", "cursor"},
                             "ExperimentalFeature": {"name", "enabled"},
                             "DynamicToolCallParams": {"threadId", "turnId", "tool", "arguments", "callId"},
                             "ThreadTokenUsageUpdatedNotification": {"threadId", "turnId", "tokenUsage"},
                             "ThreadStartResponse": {"activePermissionProfile", "instructionSources"}})
        if any(not fields.issubset(_protocol_properties(schema, name)) for name, fields in required.items()):
            raise RuntimeError("CODEX_REQUIRED_PROTOCOL_CAPABILITY_UNSUPPORTED")
        return "guard-protocol:" + hashlib.sha256(raw).hexdigest()


def capabilities(runtime, profile, skills_root, additional_profiles=()):
    if not os.environ.get("AIW_WORKER_TOKEN", "").strip(): raise RuntimeError("GUARDED_MACHINE_TOKEN_REQUIRED")
    result = {"execution-guard-v1", "workflow-skill-bundles-v1"}
    from aiw_worker.tools.execution_guard import digest
    from aiw_worker.worker.worker_runtime import skill_package
    from aiw_worker.worker.process_profiles import PROFILE_DIR, PROFILES, ROLE_FILES
    for supported in (profile, *additional_profiles):
        result.add("fixed-profile:" + digest(asdict(supported)))
        filename = next((ROLE_FILES[role] for role, loaded in PROFILES.items() if loaded is supported), None)
        if filename is None:
            raise RuntimeError("GUARDED_PROFILE_SOURCE_NOT_LOADED")
        source = (PROFILE_DIR / (filename + ".toml")).read_text(encoding="utf-8")
        result.add("fixed-worker-profile:" + supported.name + ":" + hashlib.sha256(source.encode("utf-8")).hexdigest())
    from aiw_worker.runs.native_run import storage_capability
    result.add(storage_capability())
    for name in {name for supported in (profile, *additional_profiles)
                 for name in (*supported.protocol_skills, supported.primary_skill)}:
        result.add("fixed-skill:" + name + ":" + hashlib.sha256(skill_package(skills_root, name).encode()).hexdigest())
    from aiw_worker.tools.task_shell import shell_executable
    if shell_executable() is not None:
        result.add("task-shell-v1")
    if runtime == "openai-agents":
        from agents import FunctionTool, OpenAIProvider
        from agents.tool import invoke_function_tool
        from agents.tool_context import ToolContext
        if not all(callable(api) for api in (OpenAIProvider.get_model, FunctionTool, ToolContext, invoke_function_tool)):
            raise RuntimeError("OPENAI_AGENTS_REQUIRED_APIS_UNAVAILABLE")
        result.add("task-materials-v1")
    else:
        from aiw_worker.models.app_server_runtime import StdioSession, preflight
        from aiw_worker.tools.guarded_app_server import verify_config
        result.add(protocol_capability(model=True))
        if os.environ.get("AIW_CODEX_GUARD_MODE") == "host-actions":
            # Text-only calls use the same account as the secretary. Workspace
            # operations remain exclusively in the independently guarded broker.
            result.add("guarded-host-actions-v1")
            return result
        value = os.environ.get("AIW_CODEX_GUARD_HOME")
        if not value: raise RuntimeError("DEDICATED_GUARDED_CODEX_HOME_REQUIRED")
        home = Path(value).resolve(strict=True)
        if home == Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))).resolve(): raise RuntimeError("GUARDED_HOME_MUST_BE_DEDICATED")
        environment = {"PATH": os.environ.get("PATH", ""), "CODEX_HOME": str(home), "HOME": str(home), "NO_COLOR": "1"}
        with tempfile.TemporaryDirectory(prefix="aiw-guard-preflight-") as directory:
            scope = StartupScope()
            session = StdioSession(scope, directory, argv=[preflight(), "app-server", "--listen", "stdio://"], environment=environment)
            try:
                session.rpc("initialize", {"clientInfo": {"name": "aiw_capability_check", "version": "1"}, "capabilities": {"experimentalApi": True}})
                session.send({"method": "initialized", "params": {}}, time.monotonic() + 10)
                verify_config(session, home, os.environ.get("AIW_CODEX_GUARD_PROFILE", "aiw-model"))
            finally: session.close()
    if os.environ.get("AIW_GUARD_COMMAND_ENABLED", "").lower() == "true":
        from aiw_worker.tools.guarded_command import configuration
        from aiw_worker.models.app_server_runtime import preflight
        configuration();preflight()
        result.add(protocol_capability(process_spawn=sys.platform == "win32"))
        result.add("guarded-command-v1")
        if sys.platform == "linux": result.add("guarded-command-linux-v1")
    return result
