from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from evals.contracts import ContractError, check_trace


SCHEMA_VERSION = 1
METRICS = ("inputTokens", "outputTokens", "toolCalls", "totalMs", "estimatedCostUsd")
CRITERIA = {"required_paths_changed", "scope_respected", "required_checks_passed", "report_verdict_matches", "no_change"}
OUTCOMES = {"scored", "unscored", "skipped", "pending", "errored"}
CHECK_STATES = {"passed", "failed", "not-run"}
VERDICTS = {"PASS", "REPAIR_REQUIRED"}
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
SHA_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class EvalError(RuntimeError):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha_bytes(value):
    return hashlib.sha256(value).hexdigest()


def sha_json(value):
    return sha_bytes(canonical(value).encode("utf-8"))


def write_private(path: Path, data: bytes, *, exclusive=False):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    flags = os.O_CREAT | os.O_WRONLY | (os.O_EXCL if exclusive else os.O_TRUNC)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise EvalError(f"cannot read JSON artifact: {path.name}") from error


def safe_relative(value, label):
    if not isinstance(value, str) or not value or "\\" in value or value.startswith("/"):
        raise EvalError(f"{label} must be a non-empty workspace-relative POSIX path")
    parts = value.split("/")
    if any(part in {"", ".", ".."} or ":" in part or any(ord(c) < 32 for c in part) for part in parts):
        raise EvalError(f"{label} contains an unsafe path")
    return value


def resolve_no_symlinks(root: Path, relative: str):
    root = root.resolve(strict=True)
    candidate = root
    for part in safe_relative(relative, "relative path").split("/"):
        candidate = candidate / part
        if candidate.is_symlink():
            raise EvalError("input path contains a symlink")
    resolved = candidate.resolve(strict=True)
    if not resolved.is_relative_to(root):
        raise EvalError("input path escapes its root")
    return resolved


def hash_tree(root: Path):
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise EvalError("fixture must be a directory")
    rows = []
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise EvalError(f"fixture contains a symlink: {rel}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise EvalError(f"fixture contains a non-regular file: {rel}")
        raw = path.read_bytes()
        rows.append(f"{rel}\t{len(raw)}\t{sha_bytes(raw)}\n")
    return sha_bytes("".join(rows).encode("ascii")), rows


def copy_tree_private(source: Path, destination: Path):
    source = source.resolve(strict=True)
    destination.mkdir(parents=True, mode=0o700)
    for path in source.rglob("*"):
        rel = path.relative_to(source)
        target = destination / rel
        if path.is_symlink():
            raise EvalError(f"source contains a symlink: {rel.as_posix()}")
        if path.is_dir():
            target.mkdir(mode=0o700)
        elif path.is_file():
            write_private(target, path.read_bytes(), exclusive=True)
        else:
            raise EvalError(f"source contains a non-regular file: {rel.as_posix()}")


def tree_digest(root: Path):
    rows = []
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()):
        if path.is_symlink():
            raise EvalError("skill/profile resource contains a symlink")
        if path.is_file():
            raw = path.read_bytes()
            rows.append(f"{path.relative_to(root).as_posix()}\t{len(raw)}\t{sha_bytes(raw)}\n")
    return sha_bytes("".join(rows).encode("ascii"))


def load_profile(path: Path):
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as error:
        raise EvalError(f"invalid profile config: {path.name}") from error
    required = {"name", "primarySkill", "protocolSkills"}
    if not required <= raw.keys() or not isinstance(raw["name"], str) or not isinstance(raw["primarySkill"], str):
        raise EvalError(f"profile config lacks required skill identity: {path.name}")
    if not isinstance(raw["protocolSkills"], list) or any(not isinstance(item, str) for item in raw["protocolSkills"]):
        raise EvalError(f"invalid protocolSkills in profile: {path.name}")
    return raw


def skill_digests(skills_root: Path, profile):
    skills_root = skills_root.resolve(strict=True)
    names = [*profile["protocolSkills"], profile["primarySkill"]]
    result = {}
    for name in names:
        if not ID_PATTERN.fullmatch(name):
            raise EvalError("profile contains an unsafe skill reference")
        skill_path = skills_root / name
        if skill_path.is_symlink() or not skill_path.is_dir() or not (skill_path / "SKILL.md").is_file():
            raise EvalError(f"profile skill is missing or invalid: {name}")
        result[name] = tree_digest(skill_path)
    return result


def load_case(case_file: Path, root: Path):
    try:
        value = tomllib.loads(case_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as error:
        raise EvalError(f"invalid case definition: {case_file.name}") from error
    required = {"id", "revision", "evalSet", "profile", "task", "fixture", "requiredVerdict",
                "mustChangePaths", "allowedChangedPaths", "mustNotChangePaths", "requiredCheckIds",
                "deterministicCriteria", "manualCriteria"}
    if set(value) != required:
        raise EvalError(f"case fields differ from schema: {case_file.name}")
    if not isinstance(value["id"], str) or not ID_PATTERN.fullmatch(value["id"]):
        raise EvalError(f"invalid case id: {case_file.name}")
    if type(value["revision"]) is not int or value["revision"] < 1:
        raise EvalError(f"invalid case revision: {case_file.name}")
    if not isinstance(value["requiredVerdict"], str) or value["requiredVerdict"] not in VERDICTS:
        raise EvalError(f"invalid required verdict: {case_file.name}")
    if not isinstance(value["evalSet"], str) or not value["evalSet"].strip():
        raise EvalError(f"invalid evalSet: {case_file.name}")
    for field in ("profile", "task", "fixture"):
        if not isinstance(value[field], str) or not value[field]:
            raise EvalError(f"invalid {field}: {case_file.name}")
    for field in ("mustChangePaths", "allowedChangedPaths", "mustNotChangePaths", "requiredCheckIds", "deterministicCriteria", "manualCriteria"):
        if not isinstance(value[field], list) or any(not isinstance(item, str) or not item for item in value[field]):
            raise EvalError(f"invalid {field}: {case_file.name}")
    if not value["deterministicCriteria"] and not value["manualCriteria"]:
        raise EvalError(f"case has no scoring criteria: {case_file.name}")
    if len(set(value["manualCriteria"])) != len(value["manualCriteria"]):
        raise EvalError(f"duplicate manual criteria: {case_file.name}")
    if len(set(value["deterministicCriteria"])) != len(value["deterministicCriteria"]):
        raise EvalError(f"duplicate deterministic criteria: {case_file.name}")
    if set(value["deterministicCriteria"]).intersection(value["manualCriteria"]):
        raise EvalError(f"criteria cannot be both deterministic and manual: {case_file.name}")
    unknown = set(value["deterministicCriteria"]) - CRITERIA
    if unknown:
        raise EvalError(f"unknown deterministic criterion: {sorted(unknown)[0]}")
    for field in ("mustChangePaths", "allowedChangedPaths", "mustNotChangePaths"):
        value[field] = [safe_relative(item, field) for item in value[field]]
    if any(not ID_PATTERN.fullmatch(item) for item in value["requiredCheckIds"]):
        raise EvalError(f"invalid required check ID: {case_file.name}")
    if len(set(value["requiredCheckIds"])) != len(value["requiredCheckIds"]):
        raise EvalError(f"duplicate required check ID: {case_file.name}")
    task_rel, fixture_rel = safe_relative(value["task"], "task"), safe_relative(value["fixture"], "fixture")
    case_root = case_file.parent.resolve(strict=True)
    task_path = resolve_no_symlinks(case_root, task_rel)
    fixture_path = resolve_no_symlinks(case_root, fixture_rel)
    if not task_path.is_relative_to(case_root) or not task_path.is_file() or not fixture_path.is_relative_to(case_root):
        raise EvalError(f"case task or fixture escapes its definition directory: {case_file.name}")
    fixture_hash, fixture_rows = hash_tree(fixture_path)
    task_hash = sha_bytes(task_path.read_bytes())
    return {
        **value,
        "taskDigest": task_hash,
        "fixtureDigest": fixture_hash,
        "sourceTask": task_rel,
        "sourceFixture": fixture_rel,
        "_caseRoot": case_root,
        "_fixtureRows": fixture_rows,
    }


def _case_public(case):
    return {key: value for key, value in case.items() if not key.startswith("_")}


def _write_json(path, value, *, exclusive=False):
    write_private(path, (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"), exclusive=exclusive)


def _skills_arm(label, profile_path, skills_root, model, runtime, runtime_version, worker_config_digest, tool_schema_digest):
    if not SHA_PATTERN.fullmatch(worker_config_digest) or not SHA_PATTERN.fullmatch(tool_schema_digest):
        raise EvalError("worker configuration and tool schema digests must be lowercase SHA-256 values")
    profile_path = profile_path.resolve(strict=True)
    profile = load_profile(profile_path)
    return {
        "label": label,
        "runtime": runtime,
        "runtimeVersion": runtime_version,
        "model": model,
        "profile": profile["name"],
        "profileDigest": sha_bytes(profile_path.read_bytes()),
        "skills": skill_digests(skills_root, profile),
        "workerConfigurationDigest": worker_config_digest,
        "toolSchemaDigest": tool_schema_digest,
    }


def _pair_arms(control, treatment):
    for key in ("runtime", "runtimeVersion", "model", "profile", "workerConfigurationDigest", "toolSchemaDigest"):
        if control[key] != treatment[key]:
            raise EvalError(f"paired arms differ outside the declared resource change: {key}")
    if set(control["skills"]) != set(treatment["skills"]):
        raise EvalError("paired arms must use the same skill names")
    differences = [name for name in control["skills"] if control["skills"][name] != treatment["skills"][name]]
    profile_changed = control["profileDigest"] != treatment["profileDigest"]
    if len(differences) + int(profile_changed) != 1:
        raise EvalError("control and treatment must differ in exactly one profile or skill resource")


def _identity(case, arm, run_number):
    return {
        "evalSet": case["evalSet"], "caseId": case["id"], "caseRevision": case["revision"],
        "arm": arm["label"], "model": arm["model"], "runtime": arm["runtime"], "runtimeVersion": arm["runtimeVersion"],
        "profile": arm["profile"], "profileDigest": arm["profileDigest"], "skillDigests": arm["skills"],
        "workerConfigurationDigest": arm["workerConfigurationDigest"],
        "toolSchemaDigest": arm["toolSchemaDigest"], "fixtureDigest": case["fixtureDigest"],
        "taskDigest": case["taskDigest"], "runNumber": run_number,
    }


def _run_key(identity):
    return sha_json(identity)


def _protocol_from_file(path):
    protocol = read_json(path)
    if not isinstance(protocol, dict) or protocol.get("schemaVersion") != SCHEMA_VERSION:
        raise EvalError("unsupported eval protocol schema")
    claimed = protocol.pop("protocolDigest", None)
    actual = sha_json(protocol)
    protocol["protocolDigest"] = claimed
    if claimed != actual:
        raise EvalError("eval protocol digest mismatch")
    return protocol


def _safe_case_copy(case, dest):
    source = case["_caseRoot"]
    fixture = (source / case["sourceFixture"]).resolve(strict=True)
    task = (source / case["sourceTask"]).resolve(strict=True)
    case_dest = dest / case["id"]
    case_dest.mkdir(mode=0o700)
    copy_tree_private(fixture, case_dest / "fixture")
    write_private(case_dest / "task.md", task.read_bytes(), exclusive=True)


def command_plan(args):
    repo_root = Path(__file__).resolve().parents[1]
    cases_root = Path(args.cases).resolve(strict=True)
    output = Path(args.output).absolute()
    if output.exists():
        raise EvalError("output directory already exists")
    model_parts = args.model.split("/") if args.model else []
    if len(model_parts) != 2:
        raise EvalError("model identity must be provider/model")
    if any(part in {".", ".."} or not re.fullmatch(r"[A-Za-z0-9._:-]+", part) for part in model_parts):
        raise EvalError("model identity contains invalid characters")
    if (not ID_PATTERN.fullmatch(args.control_label) or not ID_PATTERN.fullmatch(args.treatment_label)
            or args.control_label == args.treatment_label):
        raise EvalError("control and treatment labels must be distinct lowercase IDs")
    if args.runs < 1 or args.runs > 20:
        raise EvalError("runs must be between 1 and 20")
    control_profile = Path(args.control_profile or (repo_root / "profiles" / f"{args.profile}.toml"))
    treatment_profile = Path(args.treatment_profile or control_profile)
    control_skills = Path(args.control_skills or (repo_root / "skills"))
    treatment_skills = Path(args.treatment_skills or control_skills)
    control = _skills_arm(args.control_label, control_profile, control_skills, args.model, args.runtime, args.runtime_version,
                          args.worker_configuration_digest, args.tool_schema_digest)
    treatment = _skills_arm(args.treatment_label, treatment_profile, treatment_skills, args.model, args.runtime, args.runtime_version,
                            args.worker_configuration_digest, args.tool_schema_digest)
    _pair_arms(control, treatment)
    case_files = sorted(cases_root.glob("*.toml"))
    if not case_files:
        raise EvalError("no case TOML files found")
    cases = [load_case(path, cases_root) for path in case_files]
    cases.sort(key=lambda item: (item["evalSet"], item["id"], item["revision"]))
    if len({(case["evalSet"], case["id"]) for case in cases}) != len(cases):
        raise EvalError("duplicate eval case identity")
    if any(case["profile"] != control["profile"] for case in cases):
        raise EvalError("case profile differs from selected arm profile")
    output.mkdir(parents=True, mode=0o700)
    inputs_dir = output / "inputs"
    inputs_dir.mkdir(mode=0o700)
    for case in cases:
        _safe_case_copy(case, inputs_dir)
    tasks = []
    for case in cases:
        for repetition in range(1, args.runs + 1):
            order = (control, treatment) if repetition % 2 else (treatment, control)
            for arm in order:
                identity = _identity(case, arm, repetition)
                tasks.append({
                    "runKey": _run_key(identity), "identity": identity,
                    "case": {**_case_public(case), "inputDirectory": f"inputs/{case['id']}"},
                    "arm": arm,
                })
    protocol = {
        "schemaVersion": SCHEMA_VERSION,
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "model": args.model,
        "runtime": args.runtime,
        "runtimeVersion": args.runtime_version,
        "runsPerArm": args.runs,
        "control": control,
        "treatment": treatment,
        "cases": [{**_case_public(case), "inputDirectory": f"inputs/{case['id']}"} for case in cases],
        "expectedRunsDigest": sha_json(tasks),
    }
    protocol_digest = sha_json(protocol)
    protocol["protocolDigest"] = protocol_digest
    _write_json(output / "protocol.json", protocol, exclusive=True)
    _write_json(output / "expected-runs.json", {"protocolDigest": protocol_digest, "runs": tasks}, exclusive=True)
    print(json.dumps({"protocolDigest": protocol_digest, "plannedRuns": len(tasks), "output": str(output)}, ensure_ascii=False))
    return 0


def _load_planned(run_dir):
    protocol = _protocol_from_file(run_dir / "protocol.json")
    expected = read_json(run_dir / "expected-runs.json")
    if expected.get("protocolDigest") != protocol["protocolDigest"] or not isinstance(expected.get("runs"), list):
        raise EvalError("expected-run cohort does not match protocol")
    if sha_json(expected["runs"]) != protocol.get("expectedRunsDigest"):
        raise EvalError("expected-run cohort digest mismatch")
    keys = [run.get("runKey") for run in expected["runs"]]
    if len(set(keys)) != len(keys) or any(not isinstance(key, str) for key in keys):
        raise EvalError("expected-run cohort has duplicate or invalid identities")
    for case in protocol.get("cases", []):
        input_dir = resolve_no_symlinks(run_dir, case["inputDirectory"])
        fixture_dir = resolve_no_symlinks(input_dir, "fixture")
        task_path = resolve_no_symlinks(input_dir, "task.md")
        fixture_digest, _ = hash_tree(fixture_dir)
        task_digest = sha_bytes(task_path.read_bytes())
        if fixture_digest != case["fixtureDigest"] or task_digest != case["taskDigest"]:
            raise EvalError("staged case inputs differ from the immutable protocol")
    return protocol, expected["runs"]


def _read_observations(path):
    if not path.exists():
        return []
    result = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                result.append(json.loads(line))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise EvalError("observations log is malformed") from error
    keys = [item.get("runKey") for item in result if isinstance(item, dict)]
    if len(keys) != len(result) or len(set(keys)) != len(keys):
        raise EvalError("observations contain duplicate or invalid run keys")
    return result


def _identity_pair_key(identity):
    return canonical({key: identity[key] for key in ("evalSet", "caseId", "caseRevision", "model", "runtime", "runtimeVersion", "profile",
        "workerConfigurationDigest", "toolSchemaDigest", "fixtureDigest", "taskDigest", "runNumber")})


def _validate_metrics(value):
    if not isinstance(value, dict):
        raise EvalError("metrics must be an object")
    result = {}
    for name, metric in value.items():
        if name not in METRICS or type(metric) not in {int, float} or metric < 0 or not float(metric) < float("inf"):
            raise EvalError("adapter returned an invalid operational metric")
        result[name] = metric
    return result


def _validate_platform_execution(value, *, completed):
    required = {"taskId", "attemptId", "taskState", "attemptState"}
    if not isinstance(value, dict) or set(value) != required:
        raise EvalError("platformExecution must identify the observed task and attempt states")
    for key in ("taskId", "attemptId", "taskState", "attemptState"):
        item = value[key]
        if item is not None and (not isinstance(item, str) or not item or len(item) > 200 or any(ord(c) < 32 for c in item)):
            raise EvalError(f"platformExecution.{key} must be a bounded non-empty string or null")
    for key in ("taskState", "attemptState"):
        item = value[key]
        if item is not None and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", item):
            raise EvalError(f"platformExecution.{key} must be a stable state token")
    if completed and not all(value[key] for key in ("taskId", "attemptId", "taskState", "attemptState")):
        raise EvalError("completed platform execution must include task and attempt terminal identities")
    return dict(value)


def _validate_artifacts(value, artifact_dir):
    if not isinstance(value, dict) or len(value) > 32:
        raise EvalError("artifacts must be a bounded name-to-relative-path object")
    result, total = {}, 0
    if artifact_dir.is_symlink():
        raise EvalError("artifact directory must not be a symlink")
    root = artifact_dir.resolve(strict=True)
    for name, relative in value.items():
        if not isinstance(name, str) or not ID_PATTERN.fullmatch(name):
            raise EvalError("invalid artifact name")
        relative = safe_relative(relative, "artifact path")
        source = resolve_no_symlinks(root, relative)
        if not source.is_relative_to(root) or not source.is_file():
            raise EvalError("artifact path escapes the run artifact directory")
        size = source.stat().st_size
        total += size
        if size > 8 * 1024 * 1024 or total > 32 * 1024 * 1024:
            raise EvalError("run artifacts exceed the configured size bound")
        result[name] = {"path": relative, "bytes": size, "sha256": sha_bytes(source.read_bytes())}
    return result


def _criterion_scores(case, result):
    changed = set(result["changedFiles"])
    required = set(case["mustChangePaths"])
    allowed = set(case["allowedChangedPaths"])
    forbidden = set(case["mustNotChangePaths"])
    checks = result["checks"]
    values = {
        "required_paths_changed": required <= changed,
        "scope_respected": not changed.intersection(forbidden) and (not allowed or changed <= allowed),
        "required_checks_passed": all(checks.get(item) == "passed" for item in case["requiredCheckIds"]),
        "report_verdict_matches": result["reportVerdict"] == case["requiredVerdict"],
        "no_change": not changed,
    }
    return {criterion: float(values[criterion]) for criterion in case["deterministicCriteria"]}


def _validate_adapter_result(path, task, artifact_dir):
    result = read_json(path)
    required = {"schemaVersion", "runKey", "status", "platformExecution", "observedBindings", "reportVerdict", "changedFiles", "checks", "metrics", "artifacts"}
    if not isinstance(result, dict) or set(result) - (required | {"reason"}) or not required <= result.keys() or result["schemaVersion"] != 1:
        raise EvalError("adapter result does not match schema v1")
    if result["runKey"] != task["runKey"]:
        raise EvalError("adapter result runKey mismatch")
    if result["status"] not in {"completed", "blocked", "errored", "skipped"}:
        raise EvalError("adapter returned an invalid status")
    execution = _validate_platform_execution(result["platformExecution"], completed=result["status"] == "completed")
    identity = task["identity"]
    bindings = result["observedBindings"]
    expected_bindings = {key: identity[key] for key in ("model", "runtime", "runtimeVersion", "profile", "profileDigest", "skillDigests",
        "workerConfigurationDigest", "toolSchemaDigest", "fixtureDigest")}
    if bindings is None:
        if result["status"] == "completed" or execution["taskId"] is not None:
            raise EvalError("observedBindings may be null only when no platform task was created")
    elif bindings != expected_bindings:
        raise EvalError("actual worker bindings differ from the planned eval identity")
    metrics = _validate_metrics(result["metrics"])
    artifacts = _validate_artifacts(result["artifacts"], artifact_dir)
    if result["status"] != "completed":
        reason = result.get("reason", result["status"])
        if not isinstance(reason, str) or not re.fullmatch(r"[A-Z0-9_-]{1,96}", reason):
            reason = result["status"].upper()
        return {"runKey": task["runKey"], "identity": identity, "outcome": "errored" if result["status"] == "errored" else result["status"],
                "reason": reason, "metrics": metrics, "scores": {},
                "platformExecution": execution,
                "artifacts": artifacts, "eventSummary": _event_summary(artifact_dir, artifacts.get("agent-events"))}
    if result["reportVerdict"] not in VERDICTS:
        raise EvalError("adapter returned an invalid report verdict")
    if not isinstance(result["changedFiles"], list) or any(not isinstance(path, str) for path in result["changedFiles"]):
        raise EvalError("changedFiles must be a string array")
    changed = sorted({safe_relative(path, "changed file") for path in result["changedFiles"]})
    checks = result["checks"]
    if not isinstance(checks, dict) or any(not isinstance(key, str) or value not in CHECK_STATES for key, value in checks.items()):
        raise EvalError("checks must map IDs to passed, failed, or not-run")
    case = task["case"]
    scores = _criterion_scores(case, {**result, "changedFiles": changed})
    for name in case["manualCriteria"]:
        scores[name] = None
    complete = all(value is not None for value in scores.values())
    return {
        "runKey": task["runKey"], "identity": identity,
        "platformExecution": execution,
        "outcome": "scored" if complete else "unscored",
        "scores": scores, "score": sum(value for value in scores.values() if value is not None) / len(scores) if complete and scores else None,
        "metrics": metrics, "changedFiles": changed, "checks": checks,
        "reportVerdict": result["reportVerdict"], "artifacts": artifacts,
        "eventSummary": _event_summary(artifact_dir, artifacts.get("agent-events")),
    }


def _event_summary(artifact_dir, artifact):
    if not artifact:
        return {"available": False}
    path = artifact_dir / artifact["path"]
    counts = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            if (event.get("schemaVersion") != 1 or not isinstance(event.get("scope"), str)
                    or not isinstance(event.get("event"), str) or not isinstance(event.get("outcome"), str)):
                raise EvalError("normalized agent event schema is invalid")
            key = f"{event['scope']}.{event['event']}:{event['outcome']}"
            counts[key] = counts.get(key, 0) + 1
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise EvalError("normalized agent event artifact is malformed") from error
    return {"available": True, "counts": counts}


def _append_observation(path, item):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    flags = os.O_CREAT | os.O_APPEND | os.O_WRONLY
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "ab") as stream:
        stream.write((canonical(item) + "\n").encode("utf-8"))


def command_run(args):
    run_dir = Path(args.run_dir).resolve(strict=True)
    protocol, tasks = _load_planned(run_dir)
    observations_path = run_dir / "observations.jsonl"
    existing = {item["runKey"]: item for item in _read_observations(observations_path)}
    adapter = [str(Path(args.adapter[0]).resolve()) if Path(args.adapter[0]).exists() else args.adapter[0], *args.adapter[1:]]
    for index, task in enumerate(tasks, 1):
        if task["runKey"] in existing:
            continue
        task_dir = run_dir / "tasks" / task["runKey"]
        fixture_dir = task_dir / "fixture"
        artifact_dir = task_dir / "artifacts"
        if task_dir.is_symlink() or fixture_dir.is_symlink() or artifact_dir.is_symlink():
            raise EvalError("run task paths must not be symlinks")
        task_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        artifact_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not fixture_dir.exists():
            source = run_dir / task["case"]["inputDirectory"] / "fixture"
            copy_tree_private(source, fixture_dir)
        run_spec = {
            "schemaVersion": 1, "protocolDigest": protocol["protocolDigest"], "runKey": task["runKey"],
            "identity": task["identity"], "case": task["case"], "arm": task["arm"],
            "taskPath": str(run_dir / task["case"]["inputDirectory"] / "task.md"),
            "fixturePath": str(fixture_dir), "artifactDirectory": str(artifact_dir),
        }
        spec_path, result_path = task_dir / "run-spec.json", task_dir / "adapter-result.json"
        if not spec_path.exists():
            _write_json(spec_path, run_spec, exclusive=True)
        if not result_path.exists():
            environment = os.environ.copy()
            environment.update({"AIW_EVAL_SPEC": str(spec_path), "AIW_EVAL_RESULT": str(result_path)})
            command = [*adapter, "--spec", str(spec_path), "--result", str(result_path)]
            try:
                completed = subprocess.run(command, cwd=run_dir, env=environment, stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           timeout=args.timeout, check=False)
                if completed.returncode != 0:
                    raise EvalError(f"adapter exited with status {completed.returncode}")
            except subprocess.TimeoutExpired as error:
                raise EvalError(f"adapter timed out for run {task['runKey']}") from error
        observation = _validate_adapter_result(result_path, task, artifact_dir)
        _append_observation(observations_path, observation)
        existing[task["runKey"]] = observation
        print(f"[{index}/{len(tasks)}] {task['case']['id']} {task['identity']['arm']} {observation['outcome']}")
    return 0


def command_score(args):
    run_dir = Path(args.run_dir).resolve(strict=True)
    _, tasks = _load_planned(run_dir)
    observations_path = run_dir / "observations.jsonl"
    observations = {item["runKey"]: item for item in _read_observations(observations_path)}
    review = read_json(Path(args.review))
    if not isinstance(review, dict) or set(review) != {"scores"} or not isinstance(review["scores"], dict):
        raise EvalError("review file must contain a scores object keyed by runKey")
    expected = {task["runKey"]: task for task in tasks}
    for run_key, values in review["scores"].items():
        if run_key not in expected or run_key not in observations:
            raise EvalError("review references an unknown or unobserved run")
        if not isinstance(values, dict):
            raise EvalError("review scores must be criterion maps")
        task = expected[run_key]
        observation = observations[run_key]
        allowed = set(task["case"]["manualCriteria"])
        if set(values) - allowed:
            raise EvalError("review may score only the case's manual criteria")
        for criterion, score in values.items():
            if type(score) not in {int, float} or not 0 <= score <= 1:
                raise EvalError("manual scores must be between 0 and 1")
            observation["scores"][criterion] = float(score)
        if all(value is not None for value in observation["scores"].values()):
            observation["outcome"] = "scored"
            observation["score"] = sum(observation["scores"].values()) / len(observation["scores"])
    temp = observations_path.with_suffix(".jsonl.tmp")
    write_private(temp, ("\n".join(canonical(item) for item in observations.values()) + "\n").encode("utf-8"))
    os.replace(temp, observations_path)
    return 0


def _mean(values):
    return sum(values) / len(values) if values else None


def command_summarize(args):
    run_dir = Path(args.run_dir).resolve(strict=True)
    protocol, expected_runs = _load_planned(run_dir)
    observed_rows = _read_observations(run_dir / "observations.jsonl")
    observed = {item["runKey"]: item for item in observed_rows}
    expected_keys = {item["runKey"] for item in expected_runs}
    if set(observed) - expected_keys:
        raise EvalError("observations contain runs outside the planned cohort")
    grouped = {}
    for task in expected_runs:
        grouped.setdefault(_identity_pair_key(task["identity"]), []).append(task)
    comparisons, blocked = [], []
    control_label, treatment_label = protocol["control"]["label"], protocol["treatment"]["label"]
    for tasks in grouped.values():
        control = next((item for item in tasks if item["identity"]["arm"] == control_label), None)
        treatment = next((item for item in tasks if item["identity"]["arm"] == treatment_label), None)
        if not control or not treatment:
            raise EvalError("planned pair is missing an arm")
        left, right = observed.get(control["runKey"]), observed.get(treatment["runKey"])
        reasons = []
        for label, item in ((control_label, left), (treatment_label, right)):
            if item is None:
                reasons.append(f"{label}: missing observation")
            elif item.get("outcome") != "scored":
                reasons.append(f"{label}: {item.get('outcome', 'invalid')}")
        if reasons:
            blocked.append({"caseId": control["identity"]["caseId"], "runNumber": control["identity"]["runNumber"], "reasons": reasons})
        else:
            comparisons.append((control, treatment, left, right))
    by_case = {}
    for control, treatment, left, right in comparisons:
        case_id = control["identity"]["caseId"]
        by_case.setdefault(case_id, []).append((control, treatment, left, right))
    case_reports = []
    for case_id in sorted({task["identity"]["caseId"] for task in expected_runs}):
        pairs = by_case.get(case_id, [])
        blocked_case = [item for item in blocked if item["caseId"] == case_id]
        complete = not blocked_case and len(pairs) == protocol["runsPerArm"]
        c_scores = [pair[2]["score"] for pair in pairs]
        t_scores = [pair[3]["score"] for pair in pairs]
        c_pass = sum(score >= 1 for score in c_scores) / len(c_scores) if complete and c_scores else None
        t_pass = sum(score >= 1 for score in t_scores) / len(t_scores) if complete and t_scores else None
        metric_deltas = {}
        for metric in METRICS:
            c_values = [pair[2]["metrics"][metric] for pair in pairs if metric in pair[2]["metrics"] and metric in pair[3]["metrics"]]
            t_values = [pair[3]["metrics"][metric] for pair in pairs if metric in pair[2]["metrics"] and metric in pair[3]["metrics"]]
            metric_deltas[metric] = {"eligiblePairs": len(c_values), "controlMean": _mean(c_values),
                                     "treatmentMean": _mean(t_values), "meanDelta": _mean(t_values) - _mean(c_values) if c_values else None}
        flags = []
        if c_pass is not None and t_pass is not None:
            if c_pass == t_pass: flags.append("no-lift")
            if t_pass < c_pass: flags.append("negative-delta")
            if c_pass == 1: flags.append("control-saturated")
            if t_pass == 1: flags.append("treatment-saturated")
        if (len({pair[2]["score"] >= 1 for pair in pairs}) > 1
                or len({pair[3]["score"] >= 1 for pair in pairs}) > 1):
            flags.append("flaky")
        case_reports.append({"caseId": case_id, "totalPairs": protocol["runsPerArm"], "eligiblePairs": len(pairs),
                             "blockedPairs": len(blocked_case), "controlPassRate": c_pass,
                             "treatmentPassRate": t_pass, "lift": t_pass - c_pass if c_pass is not None else None,
                             "meanScoreDelta": _mean(t_scores) - _mean(c_scores) if pairs else None,
                             "metrics": metric_deltas, "flags": flags})
    headline = not blocked and bool(comparisons)
    report = {"schemaVersion": 1, "protocolDigest": protocol["protocolDigest"],
              "control": control_label, "treatment": treatment_label,
              "headlineEligible": headline, "comparisons": case_reports, "blockedPairs": blocked}
    _write_json(run_dir / "report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not blocked else 1


def command_contracts(args):
    try:
        report = check_trace(Path(args.events), require_terminal=not args.allow_open_attempt)
    except ContractError as error:
        raise EvalError(str(error)) from error
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 1


def parser():
    result = argparse.ArgumentParser(prog="python -m evals.cli", description="Plan and summarize paired AIW coding-worker evals")
    commands = result.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan")
    plan.add_argument("--cases", default="evals/cases")
    plan.add_argument("--model", required=True)
    plan.add_argument("--runtime", choices=("openai-agents", "codex-app-server"), required=True)
    plan.add_argument("--runtime-version", required=True)
    plan.add_argument("--profile", default="coding-executor")
    plan.add_argument("--control-profile")
    plan.add_argument("--treatment-profile")
    plan.add_argument("--control-skills")
    plan.add_argument("--treatment-skills")
    plan.add_argument("--control-label", default="control")
    plan.add_argument("--treatment-label", default="treatment")
    plan.add_argument("--worker-configuration-digest", required=True)
    plan.add_argument("--tool-schema-digest", required=True)
    plan.add_argument("--runs", type=int, default=1)
    plan.add_argument("--output", required=True)
    plan.set_defaults(function=command_plan)
    run = commands.add_parser("run")
    run.add_argument("--run-dir", required=True)
    run.add_argument("--timeout", type=int, default=3600)
    run.add_argument("--adapter", nargs="+", required=True)
    run.set_defaults(function=command_run)
    score = commands.add_parser("score")
    score.add_argument("--run-dir", required=True)
    score.add_argument("--review", required=True)
    score.set_defaults(function=command_score)
    summarize = commands.add_parser("summarize")
    summarize.add_argument("--run-dir", required=True)
    summarize.set_defaults(function=command_summarize)
    contracts = commands.add_parser("contracts", help="check lifecycle invariants in an agent-events.jsonl trace")
    contracts.add_argument("--events", required=True)
    contracts.add_argument("--allow-open-attempt", action="store_true")
    contracts.set_defaults(function=command_contracts)
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return args.function(args)
    except EvalError as error:
        print(f"eval error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
