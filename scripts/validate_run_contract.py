#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import posixpath
from pathlib import Path
from typing import Any

ALLOWED_TASK_TYPES = {
    "quick-fix", "feature", "product-feature", "architecture", "semantic-system",
    "security-data", "release", "investigation", "documentation", "prototype"
}
ALLOWED_RISKS = {"low", "medium", "high", "critical"}
ALLOWED_TASK_STATES = {"proposed", "ready", "in_progress", "blocked", "review", "done", "cancelled"}
ALLOWED_HANDOFF = {"none", "boundary", "always"}
TERMINAL_REQUIRED = {"done", "blocked", "cancelled"}


def fail(errors: list[str]) -> int:
    for error in errors:
        print(f"FAIL: {error}")
    return 1


def load(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError("root must be an object")
    return value


def has_cycle(tasks: list[dict[str, Any]]) -> bool:
    deps = {str(task.get("id")): strings(task.get("depends_on")) for task in tasks}
    state: dict[str, int] = {}

    def visit(node: str) -> bool:
        marker = state.get(node, 0)
        if marker == 1:
            return True
        if marker == 2:
            return False
        state[node] = 1
        for dep in deps.get(node, []):
            if visit(dep):
                return True
        state[node] = 2
        return False

    return any(visit(node) for node in deps)


def strings(value: Any) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def static_prefix(pattern: str) -> tuple[str, bool]:
    """Return the literal part of a glob and whether the pattern had a wildcard."""
    literal: list[str] = []
    for part in posixpath.normpath(pattern).split("/"):
        if any(char in part for char in "*?["):
            return "/".join(literal), True
        literal.append(part)
    return "/".join(literal), False


def overlaps(first: str, second: str) -> bool:
    """Conservative: two patterns overlap when one literal prefix contains the other."""
    (a, _), (b, _) = static_prefix(first), static_prefix(second)
    a, b = ("" if a == "." else a), ("" if b == "." else b)
    return a == b or not a or not b or a.startswith(b + "/") or b.startswith(a + "/")


def validate_progress(tasks: list[dict[str, Any]], contract: dict[str, Any]) -> list[str]:
    """Check that task states are earned: dependencies, evidence, verifier and leases."""
    errors: list[str] = []
    by_id = {str(task.get("id")): task for task in tasks}
    for task_id, task in by_id.items():
        status = task.get("status")
        if status in {"ready", "in_progress", "review", "done"}:
            for dep in strings(task.get("depends_on")):
                if dep in by_id and by_id[dep].get("status") != "done":
                    errors.append(f"{task_id}: {status} while dependency {dep} is not done")
        if status in {"review", "done"}:
            evidence = task.get("evidence")
            if not isinstance(evidence, list) or not evidence:
                errors.append(f"{task_id}: {status} requires evidence")
            else:
                for item in evidence:
                    if not isinstance(item, dict) or not item.get("sensor") or not item.get("result"):
                        errors.append(f"{task_id}: each evidence item needs sensor and result")
                        break
        if status == "blocked" and not task.get("blocked_reason"):
            errors.append(f"{task_id}: blocked requires blocked_reason; use proposed for a task waiting on dependencies")

    verification = contract.get("verification")
    if isinstance(verification, dict) and verification.get("independent_context_required") is True:
        independent = any(
            by_id[dep].get("owner") != task.get("owner")
            for task in by_id.values() if task.get("owner")
            for dep in strings(task.get("depends_on")) if dep in by_id and by_id[dep].get("owner")
        )
        if not independent:
            errors.append("independent verification requires a dependent task with a different owner")

    active = [task for task in by_id.values() if task.get("status") == "in_progress"]
    for index, first in enumerate(active):
        for second in active[index + 1:]:
            pairs = [(a, b) for a in strings(first.get("files")) for b in strings(second.get("files")) if overlaps(a, b)]
            if pairs and not (first.get("integration_owner") and first.get("integration_owner") == second.get("integration_owner")):
                errors.append(f"{first.get('id')} and {second.get('id')}: overlapping active leases on {pairs[0][0]}; "
                              "serialize them or set the same integration_owner")
    return errors


def validate(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for key in ["schema_version", "run_id", "goal", "task_type", "risk", "scope", "workspace", "permissions", "requirements", "tasks", "terminal_states", "stop_conditions", "escalation_conditions", "verification", "release", "handoff"]:
        if key not in data:
            errors.append(f"missing key: {key}")

    for key in ["scope", "workspace", "permissions", "verification", "release", "handoff"]:
        if key in data and not isinstance(data[key], dict):
            errors.append(f"{key} must be an object")

    if data.get("task_type") not in ALLOWED_TASK_TYPES:
        errors.append(f"unsupported task_type: {data.get('task_type')}")
    if data.get("risk") not in ALLOWED_RISKS:
        errors.append(f"unsupported risk: {data.get('risk')}")

    scope = data.get("scope") if isinstance(data.get("scope"), dict) else {}
    if not scope.get("include"):
        errors.append("scope.include must not be empty")
    if "exclude" not in scope:
        errors.append("scope.exclude must be explicit")

    permissions = data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
    for key in ["filesystem", "network", "credentials", "production", "financial_actions", "public_communications"]:
        if key not in permissions:
            errors.append(f"permissions missing: {key}")
    release_block = data.get("release") if isinstance(data.get("release"), dict) else {}
    if permissions.get("production") is True and release_block.get("approval_required") is not True:
        errors.append("production permission requires release.approval_required=true")
    if permissions.get("financial_actions") is True:
        errors.append("financial_actions must remain false in an autonomous run contract")

    requirements = data.get("requirements") if isinstance(data.get("requirements"), list) else []
    req_ids = [str(req.get("id")) for req in requirements if isinstance(req, dict)]
    if len(req_ids) != len(set(req_ids)):
        errors.append("requirement IDs must be unique")
    if any(not req_id or req_id == "None" for req_id in req_ids):
        errors.append("every requirement needs an id")

    tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    if not tasks:
        errors.append("tasks must not be empty")
    task_ids = [str(task.get("id")) for task in tasks if isinstance(task, dict)]
    if len(task_ids) != len(set(task_ids)):
        errors.append("task IDs must be unique")
    known = set(task_ids)
    requirement_set = set(req_ids)
    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            errors.append(f"tasks[{index}] must be an object")
            continue
        task_id = str(task.get("id"))
        if task.get("status") not in ALLOWED_TASK_STATES:
            errors.append(f"{task_id}: invalid status")
        if not task.get("done_when"):
            errors.append(f"{task_id}: done_when must not be empty")
        if not task.get("sensors"):
            errors.append(f"{task_id}: sensors must not be empty")
        if not task.get("rollback"):
            errors.append(f"{task_id}: rollback is required")
        if not task.get("owner"):
            errors.append(f"{task_id}: owner is required")
        for dep in strings(task.get("depends_on")):
            if dep not in known:
                errors.append(f"{task_id}: unknown dependency {dep}")
            if dep == task_id:
                errors.append(f"{task_id}: cannot depend on itself")
        for req_id in strings(task.get("requirement_ids")):
            if req_id not in requirement_set:
                errors.append(f"{task_id}: unknown requirement {req_id}")
    task_objects = [task for task in tasks if isinstance(task, dict)]
    if has_cycle(task_objects):
        errors.append("task dependency graph contains a cycle")
    errors.extend(validate_progress(task_objects, data))
    covered = {req for task in task_objects if task.get("status") != "cancelled" for req in strings(task.get("requirement_ids"))}
    for req_id in req_ids:
        if req_id not in covered:
            errors.append(f"requirement {req_id} is not covered by any task")

    terminal = set(strings(data.get("terminal_states")))
    if not TERMINAL_REQUIRED.issubset(terminal):
        errors.append("terminal_states must include done, blocked and cancelled")
    if not data.get("stop_conditions"):
        errors.append("stop_conditions must not be empty")
    if not data.get("escalation_conditions"):
        errors.append("escalation_conditions must not be empty")

    verification = data.get("verification") if isinstance(data.get("verification"), dict) else {}
    if not verification.get("required_sensors"):
        errors.append("verification.required_sensors must not be empty")
    if verification.get("blind_spots_must_be_reported") is not True:
        errors.append("verification.blind_spots_must_be_reported must be true")
    if data.get("risk") in {"high", "critical"} and verification.get("independent_context_required") is not True:
        errors.append("high/critical risk requires independent verification context")

    release = data.get("release") if isinstance(data.get("release"), dict) else {}
    if release.get("reaches_users") and not release.get("rollback"):
        errors.append("user-facing release requires rollback")
    if release.get("reaches_users") and release.get("approval_required") is not True:
        errors.append("user-facing release requires explicit approval")

    handoff = data.get("handoff") if isinstance(data.get("handoff"), dict) else {}
    if handoff.get("mode") not in ALLOWED_HANDOFF:
        errors.append("handoff.mode must be none, boundary or always")
    if handoff.get("mode") == "boundary" and not handoff.get("required_when"):
        errors.append("boundary handoff requires required_when conditions")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Harness run contract")
    parser.add_argument("path", nargs="?", default="templates/RUN_CONTRACT.json")
    args = parser.parse_args()
    try:
        data = load(Path(args.path))
    except ValueError as exc:
        return fail([str(exc)])
    errors = validate(data)
    if errors:
        return fail(errors)
    print(f"Run contract valid: {data['run_id']} tasks={len(data['tasks'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
