"""Worker-specific routing and evidence for the shared Codex transport."""
import os

from aiw_model.codex import (MODEL_ONLY_DISABLED, CodexRpcError, StdioSession,
    check_tool_result, preflight, response_text, run_turn, skill_file_output, verify_model_only_tools)


class CodexAppServerRuntime:
    type = "codex-app-server"

    def run(self, client, request, on_session):
        if request.broker is not None:
            if os.environ.get("AIW_CODEX_GUARD_MODE") == "host-actions":
                from aiw_worker.tools.guarded_text_runtime import run
                return run(request, on_session)
            from aiw_worker.tools.guarded_app_server import run_guarded
            return run_guarded(request, on_session)
        from aiw_worker.runs.run_channel import bind
        bind(request, "codex-native")
        from aiw_worker.runs.run_contract import observe_context
        skill_tool = None
        if getattr(request.attempt, "skill_files", None) and not request.model_only:
            from aiw_worker.workspace.skill_files import TOOL
            skill_tool = TOOL
        return run_turn(request, on_session, observe_context=observe_context, skill_tool=skill_tool)
