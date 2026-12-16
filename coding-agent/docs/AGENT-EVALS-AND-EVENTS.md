# Coding Agent Evals and Runtime Events

Status: first worker-side increment implemented. Normalized events and eval artifacts remain private; the Worker and Control Plane wire contracts are unchanged.

## Decision

Add two complementary forms of evidence for coding-agent changes:

1. **Behavioral evals** compare model outcomes on a fixed set of representative coding tasks when a skill, profile, prompt, or runtime changes.
2. **Runtime contract checks** verify deterministic lifecycle behavior such as tool denial, cancellation, unknown outcomes, and final-report validation.

Keep the existing attempt evidence and lease-scoped `RunChannel`. Introduce stable event semantics at the worker boundary before considering any new control-plane event type. Evals consume the existing worker/runtime boundary; they do not become a second task scheduler.

## Current worker boundary

- `Attempt` owns cancellation, operation lifetime, and terminal evidence in `aiw_worker/worker/worker_runtime.py`.
- `ContextLedger` records model context projections and runtime capabilities in `aiw_worker/runs/run_contract.py`.
- The OpenAI runtime drives model requests and guarded tool execution in `aiw_worker/models/openai_api_runtime.py`.
- The guarded App Server runtime receives native turn and item events in `aiw_worker/tools/guarded_app_server.py`.
- `RunChannel` forwards an allowlisted set of metadata events and filters payload fields in `aiw_worker/runs/run_channel.py`.
- Candidate reports are checked before delivery in `aiw_worker/runs/completion_validation.py`.

These are related but distinct layers. A model request is not always a platform turn: OpenAI can make multiple requests during one attempt, while App Server owns a native turn boundary. A proposed tool call is not proof that the tool started, and an interrupted call is not necessarily known to have stopped.

## Event semantics

Use four scopes in analysis and artifacts:

| Scope | Meaning | Existing evidence examples |
| --- | --- | --- |
| Attempt | One leased worker execution and its terminal disposition | `attempt-started`, `attempt-terminal` |
| Model request | One request sent to a model backend, including purpose and usage outcome | `model-request`, `model-terminal`, `context-projected` |
| Tool call | One model-proposed operation through policy, execution, and result | `tool-proposed`, `tool-started`, `tool-terminal` |
| Workspace operation | One guarded workspace operation and its platform receipt | `guard-intent`, `guard-start`, `guard-finished` |
| Validation | A candidate result accepted or rejected by the completion contract | `validation-passed`, `validation-failed` |

The intended tool progression is:

```text
proposed -> admitted/started -> completed | failed | unknown
       \-> blocked
```

`blocked` means the tool did not execute. `unknown` means execution may have had an effect but the worker cannot establish its result. Neither state may be normalized to successful completion. A report is deliverable only after completion validation and the existing result-delivery protocol succeed.

### Normalized private event envelope

If the worker later needs a queryable event stream across runtimes, use a closed schema rather than arbitrary status strings:

```json
{
  "schemaVersion": 1,
  "attemptId": "...",
  "sequence": 12,
  "scope": "tool-call",
  "event": "completed",
  "runtime": "openai-agents-python",
  "requestId": "request-2",
  "callId": "...",
  "operationId": "...",
  "occurredAt": "...",
  "outcome": "success",
  "metadata": {"toolName": "read", "durationMs": 12}
}
```

Rules:

- `scope`, `event`, and `outcome` are validated values, not free-form model text.
- `attemptId` is required; `requestId`, `callId`, and `operationId` are optional when a runtime does not expose them.
- `sequence` is monotonic within one attempt and assigned by the evidence owner.
- `metadata` is allowlisted, bounded, and excludes prompts, model output, tool arguments/results, credentials, and raw provider errors. Digests may identify content without storing it.
- A source adapter maps backend-specific events into this vocabulary. It must preserve distinctions that cannot be mapped safely, especially `blocked`, `failed`, `cancelled`, and `unknown`.
- Do not publish this as a new `/execution-run` event type until the control-plane contract accepts it. The first use can be local eval artifacts or private evidence only.
- The first projection writes `agent-events.jsonl` beside the existing private attempt evidence. A guard intent without a start receipt remains an unconfirmed proposal; it is not relabeled as blocked or completed.

This envelope is a future-compatible sketch, not an instruction to duplicate every existing event. The first implementation should reuse existing evidence facts and only add a normalized projection where consumers need it.

## Behavioral eval protocol

### Run identity

Every run should be attributable to:

- eval set and case ID/revision;
- model provider and model ID;
- worker runtime and relevant runtime version;
- profile ID/revision and primary/protocol skill digests;
- worker configuration and tool-schema digests;
- fixture repository base revision;
- arm (`control` or `treatment`) and repetition number.

The protocol manifest is immutable for a run and hashed. Store an expected-run list before execution, then append one observation per planned run. Preserve the session/evidence artifact in a restricted directory so a score can be reviewed against what actually happened.

### Case shape

A v1 case should define:

```yaml
id: repair-small-regression
revision: 1
fixture: fixtures/repair-small-regression
profile: coding-work-package-executor
task: task.md
acceptance:
  required_files: [src/example.py]
  checks: [python -m unittest]
  constraints:
    - no unrelated file changes
    - report actual check outcomes
scoring:
  deterministic: [patch_applies, required_checks_pass, scope_respected]
  review: [change_correctness, explanation_supported_by_evidence]
```

Cases must use disposable fixture workspaces. They must not depend on a live repository, external account, or side effect that cannot be reset. Acceptance rules are owned by the case; model self-report is evidence to inspect, not the judge.

### Paired comparison

- Control and treatment differ in one declared change, such as one skill revision. Keep task text, fixture, model, runtime, configuration, and tool permissions fixed.
- Plan the full cohort before running. Alternate arm order across repetitions to reduce ordering bias.
- Pair only exact identities (case revision, model/runtime/configuration, repetition, arm). Missing, errored, skipped, or unscored observations block that pair from the headline comparison.
- Report blocked-pair reasons instead of silently dropping runs.
- Report quality and operational metrics separately: acceptance score/pass rate, constraint violations, tool failure recovery, input/output tokens, elapsed time, and cost where known.
- Mark flaky cases when repeated outcomes differ. Do not claim lift when the cohort is incomplete or when the control is already saturated.

Use deterministic acceptance for facts the fixture can verify, and a documented reviewer rubric only for qualities that cannot be checked deterministically. Preserve raw model sessions privately; the summary report should contain no prompt or source-code excerpts by default.

## Runtime contract checks

Keep these separate from model-scored evals. Use controllable model/tool doubles and assert observable state/evidence at the worker boundary:

| Scenario | Expected observation |
| --- | --- |
| Tool is denied before execution | Proposed/blocked is recorded; no successful tool-start or side effect is claimed |
| Tool completes | Start and exactly one terminal result share the call identity |
| Cancellation arrives during a tool/model operation | Attempt reaches the existing cancellation path; unresolved resource state remains unknown until quiescence is confirmed |
| Provider response is partial or outcome ambiguous | Operation is retained as unknown/reconciliation-required, not failed-successfully |
| Candidate report fails validation | Validation failure precedes any accepted/delivered result; bounded correction policy remains authoritative |
| Attempt exits | Exactly one terminal attempt disposition is persisted |

These checks validate event and lifecycle semantics. They do not estimate whether a skill improves coding quality.

## First implementation sequence

1. Select a small coding eval set with disposable fixtures and reviewed acceptance rules. Include one normal repair, one task with a required check, one no-change/insufficient-evidence case, and one constrained-scope case.
2. Add a runner that records immutable protocol metadata, planned identities, normalized observations, restricted session/evidence artifacts, and paired summaries. Reuse existing runtime/control-plane contracts rather than creating a parallel worker lifecycle.
3. Add the closed event vocabulary as an internal adapter/projection. Initially keep current persisted and `/execution-run` event names compatible; do not emit new platform event types.
4. Use the new event projection in the eval artifact to explain outcomes (for example, tool denied, tool failed, cancellation unknown, validation rejected) without storing raw content.
5. After a representative run establishes data quality, consider whether any normalized events need to cross the control-plane boundary. That requires a coordinated protocol change and compatibility evidence.

## Implementation status and remaining integration

- `aiw_worker/runs/agent_events.py` projects existing attempt evidence into a bounded, allowlisted private JSONL stream. It correlates model requests where the runtime exposes request boundaries, carries call/operation identities, and does not alter platform events.
- `aiw_worker/runs/context_window.py` records a bounded recent workspace activity note in OpenAI API HistoryWindow compaction. App Server compaction remains backend-managed.
- `evals/cli.py` plans a paired cohort, hashes profile/skill/config/tool schema/task/fixture identity, stages private immutable inputs, runs sequentially through an operator-supplied adapter, scores deterministic and manual criteria separately, and reports incomplete pairs as blocked.
- `evals/contracts.py` checks normalized traces for lifecycle invariants. It is a diagnostic command (`python -m evals.cli contracts --events <private-trace>`), separate from model quality scoring.
- Four disposable starter cases cover normal repair, a required check, insufficient evidence/no change, and constrained scope.
- The adapter remains deployment-specific: Worker Protocol exposes claim/start/heartbeat/complete, but task creation belongs to the authenticated platform task/workflow intake. The adapter must use that existing intake and Worker lease flow, then return actual CP task ID, Worker attempt ID, terminal states, exact observed bindings, and platform check receipts. The runner does not create a parallel scheduler or write platform state directly.
- Raw sessions and evidence may contain prompts and source code. Keep the run directory access restricted and apply the organization’s retention policy. The event projection has a 1 MiB / 20,000-event bound; eval artifacts have per-file and per-run size bounds.

## Decisions still needed before a representative benchmark

- Select the initial supported runtime/model and provide the exact Worker configuration and tool-schema digests.
- Choose the one control/treatment change. The planner currently permits exactly one profile file or one skill resource to differ.
- Assign an independent reviewer for the manual case criteria. Deterministic checks never infer success from model self-report.
- Set an approved retention/access policy for session artifacts before storing real runs.

No eval was executed while implementing this increment. A planned cohort or generated score is not evidence until the adapter runs the real platform flow and the artifacts and review are inspected.
