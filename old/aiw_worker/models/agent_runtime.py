"""Backend-neutral boundary for model execution in a claimed worker attempt."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


from aiw_model.support import HOST_ACTION_INSTRUCTIONS
from aiw_worker.worker.process_profiles import ProcessProfile
from aiw_worker.worker.worker_runtime import Attempt


@dataclass(frozen=True)
class AgentRunRequest:
    attempt: Attempt
    workspace: str
    profile: ProcessProfile
    instruction: str
    model: str | None
    reasoning_effort: str
    network_access: bool
    service_tier: str | None
    sandbox: str
    approval_mode: str
    broker: Any = None
    # Host owns tools and business state; this call must return text only.
    model_only: bool = False
    executable: str | None = None
    # Host metadata only; never interpreted as model instructions or tool authority.
    context_purpose: str = "task"
    context_parts: tuple[tuple[str, Any], ...] = ()
    candidate_validator: Any = None
    # In-memory task-scoped accessor; never contains a renewable credential.
    credential_provider: Any = None
    # Frozen, explicitly selected task inputs. No local paths or renewable credentials.
    model_images: tuple[dict[str, str], ...] = ()
    # Explicit source bytes frozen by the task owner; only their manifest enters the initial model input.
    reference_materials: tuple[dict[str, str], ...] = ()
    # Owner-private metadata outbox and original lease; never part of model input.
    usage_outbox: Any = None
    usage_task: Any = None


class AgentRuntime(Protocol):
    """Executes one prompt and reports the session needed by lease heartbeats."""

    @property
    def type(self) -> str: ...

    def run(self, client: Any, request: AgentRunRequest, on_session: Any) -> str: ...
