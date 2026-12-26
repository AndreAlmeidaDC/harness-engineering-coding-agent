#!/usr/bin/env python3
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "scripts" / "validate_run_contract.py"
BASE = json.loads((ROOT / "templates" / "RUN_CONTRACT.json").read_text(encoding="utf-8"))


def run_contract(payload: dict) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "run.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return subprocess.run([sys.executable, str(VALIDATOR), str(path)], capture_output=True, text=True)


class ContractTests(unittest.TestCase):
    def test_reference_contract_passes(self):
        proc = run_contract(copy.deepcopy(BASE))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_cycle_fails(self):
        data = copy.deepcopy(BASE)
        data["tasks"][0]["depends_on"] = ["TASK-002"]
        proc = run_contract(data)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("cycle", proc.stdout)

    def test_unknown_dependency_fails(self):
        data = copy.deepcopy(BASE)
        data["tasks"][1]["depends_on"] = ["TASK-X"]
        proc = run_contract(data)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("unknown dependency", proc.stdout)

    def test_task_without_sensor_fails(self):
        data = copy.deepcopy(BASE)
        data["tasks"][0]["sensors"] = []
        proc = run_contract(data)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("sensors", proc.stdout)

    def test_financial_autonomy_fails(self):
        data = copy.deepcopy(BASE)
        data["permissions"]["financial_actions"] = True
        proc = run_contract(data)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("financial_actions", proc.stdout)

    def test_high_risk_requires_independent_verifier(self):
        data = copy.deepcopy(BASE)
        data["risk"] = "high"
        data["verification"]["independent_context_required"] = False
        proc = run_contract(data)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("independent verification", proc.stdout)

    def test_user_release_requires_rollback(self):
        data = copy.deepcopy(BASE)
        data["release"]["reaches_users"] = True
        data["release"]["rollback"] = ""
        proc = run_contract(data)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("rollback", proc.stdout)

    def test_boundary_handoff_requires_conditions(self):
        data = copy.deepcopy(BASE)
        data["handoff"]["required_when"] = []
        proc = run_contract(data)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("required_when", proc.stdout)

    def assert_rejected(self, data, fragment):
        proc = run_contract(data)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn(fragment, proc.stdout)

    def test_done_requires_evidence(self):
        data = copy.deepcopy(BASE)
        data["tasks"][0]["status"] = "done"
        self.assert_rejected(data, "done requires evidence")
        data["tasks"][0]["evidence"] = [{"sensor": "unit tests", "result": "exit 0, 12 passed"}]
        self.assertEqual(run_contract(data).returncode, 0)

    def test_work_cannot_start_before_its_dependency(self):
        data = copy.deepcopy(BASE)
        data["tasks"][1]["status"] = "in_progress"
        self.assert_rejected(data, "dependency TASK-001 is not done")

    def test_author_cannot_be_the_only_verifier(self):
        data = copy.deepcopy(BASE)
        data["tasks"][1]["owner"] = data["tasks"][0]["owner"]
        self.assert_rejected(data, "different owner")

    def test_overlapping_active_leases_need_an_integration_owner(self):
        data = copy.deepcopy(BASE)
        third = {**copy.deepcopy(data["tasks"][0]), "id": "TASK-003", "owner": "other", "files": ["src/feature/api.py"]}
        data["tasks"].append(third)
        for task in (data["tasks"][0], third):
            task["status"] = "in_progress"
        self.assert_rejected(data, "overlapping active leases")
        for task in (data["tasks"][0], third):
            task["integration_owner"] = "lead"
        self.assertEqual(run_contract(data).returncode, 0)
        third["files"] = ["src/feature-two/**"]
        third.pop("integration_owner")
        self.assertEqual(run_contract(data).returncode, 0)

    def test_blocked_needs_a_reason_and_requirements_need_a_task(self):
        data = copy.deepcopy(BASE)
        data["tasks"][1]["status"] = "blocked"
        self.assert_rejected(data, "blocked_reason")
        data = copy.deepcopy(BASE)
        data["requirements"].append({"id": "REQ-009", "text": "Orphan", "source": "user"})
        self.assert_rejected(data, "REQ-009 is not covered")

    def test_malformed_values_fail_without_a_crash(self):
        for key, value in {"terminal_states": [{}], "release": None, "tasks": [None], "scope": [], "handoff": 3}.items():
            data = copy.deepcopy(BASE)
            data[key] = value
            proc = run_contract(data)
            self.assertEqual(proc.returncode, 1, key + proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)


if __name__ == "__main__":
    unittest.main()
