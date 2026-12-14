# Coding worker evals

This package plans and summarizes paired coding-worker runs. It does not create platform tasks or lease work itself. Supply an adapter that submits each planned case through the existing Control Plane and Worker contracts, then returns the observed task bindings, check receipts, metrics, verdict, and private artifact references. This keeps the platform as the only scheduler.

The Worker Protocol itself exposes claim/start/heartbeat/complete, not a task-creation route. Task creation must use the deployment's existing authenticated task or workflow intake. The adapter must not insert task rows or call internal services directly. Keep the platform's task creation policy, worker matching, lease, report validation, and evidence paths in force.

Each case's `requiredCheckIds` must refer to actual command IDs already available to that task through the platform command catalog. The adapter must carry those IDs into the created task and arrange for the staged fixture to be the worker's authorized repository/workspace at the planned base revision. The worker's normal guard then records check receipts and requires them before delivery. If the deployment cannot provide an isolated fixture workspace or those command IDs under its existing authorization model, report the run as blocked; do not substitute local subprocess checks or bypass the guard.

## Paired protocol

The protocol requires a model and runtime, worker configuration and tool-schema SHA-256 digests, and control/treatment profile and skill roots. The two arms must match except for exactly one profile file or one skill resource. Case inputs are copied into a private run directory and hashed. The protocol and full expected-run cohort are written before execution; the expected cohort digest is covered by the protocol digest. Each arm uses a fresh disposable fixture copy.

Four starter cases live in `cases/`: a normal repair, a required check, an insufficient-evidence/no-change task, and a constrained-scope repair. Deterministic scoring uses the case's path, check receipt, and verdict rules. Manual criteria are scored separately from a reviewer JSON file; a run remains unscored until every criterion has a value.

## Commands

From the repository root, provide the configuration digests from the actual Worker deployment:

```powershell
python -m evals.cli plan `
  --model openai/gpt-5 `
  --runtime openai-agents `
  --runtime-version <deployed-runtime-version> `
  --worker-configuration-digest <64-lowercase-hex> `
  --tool-schema-digest <64-lowercase-hex> `
  --runs 2 `
  --output .private-evals/coding-v1

python -m evals.cli run `
  --run-dir .private-evals/coding-v1 `
  --adapter path/to/aiw-eval-adapter.exe

python -m evals.cli score `
  --run-dir .private-evals/coding-v1 `
  --review reviewer-scores.json

python -m evals.cli summarize --run-dir .private-evals/coding-v1
```

The adapter is invoked once per expected run with `--spec <path> --result <path>` and the same paths in `AIW_EVAL_SPEC` and `AIW_EVAL_RESULT`. It must execute the run through the platform's normal task claim, lease, heartbeat, completion, and evidence flow. It receives a spec containing the run identity, task file, disposable fixture directory, and private artifact directory. It should write one JSON result with this shape:

```json
{
  "schemaVersion": 1,
  "runKey": "the-spec-run-key",
  "status": "completed",
  "platformExecution": {
    "taskId": "actual-control-plane-task-id",
    "attemptId": "actual-worker-attempt-id",
    "taskState": "actual-task-terminal-state",
    "attemptState": "actual-attempt-terminal-state"
  },
  "observedBindings": {
    "model": "provider/model",
    "runtime": "openai-agents",
    "runtimeVersion": "deployed-runtime-version",
    "profile": "coding-work-package-executor",
    "profileDigest": "sha256",
    "skillDigests": {"coding-work-package-executor": "sha256"},
    "workerConfigurationDigest": "sha256",
    "toolSchemaDigest": "sha256",
    "fixtureDigest": "sha256"
  },
  "reportVerdict": "PASS",
  "changedFiles": ["src/example.py"],
  "checks": {"example-regression": "passed"},
  "metrics": {"inputTokens": 100, "outputTokens": 20, "toolCalls": 3, "totalMs": 1200},
  "artifacts": {"agent-events": "agent-events.jsonl", "session": "session.json"}
}
```

`platformExecution` must contain exactly `taskId`, `attemptId`, `taskState`, and `attemptState`; use `null` only when the platform did not create or start that object. Completed runs require all four actual values. `observedBindings` may be `null` only when no platform task was created; otherwise it must exactly match the planned runtime, model, profile, configuration, tool schema, and fixture identity. For `status`, use `blocked` when platform policy prevented execution, `errored` when the worker failed, or `skipped` when the planned run could not be attempted. In those cases, include `reason` as a stable uppercase reason code, plus `metrics` and `artifacts`; no quality score is inferred. A completed run must report exact observed bindings and actual platform check receipts. Never infer a passed check from model text. Keep raw session/evidence material under the provided artifact directory; the runner records relative paths, size, and digest, with limits of 8 MiB per file and 32 MiB per run.

Reviewer input is JSON of the form `{"scores": {"<runKey>": {"change_correctness": 1, "explanation_supported_by_evidence": 0.5}}}`. Scores are numeric values from 0 to 1 and may name only the case's `manualCriteria`. Keep reviewer identity and rationale in your organization’s approved review record; do not place prompts or source excerpts in the summary.

The summary blocks missing, errored, skipped, blocked, and unscored pairs. It reports headline eligibility only when the entire planned cohort is scored. Token, duration, tool-call, and cost measures are operational metrics, not quality scores. The private run directory contains task material and model sessions; apply the organization's restricted access and retention policy.
