"""Public-runtime failure injection: no receipt is mistaken for completed work."""
import json
from pathlib import Path
import pytest

from core.verification import verify_read_result, run_verified_read
from runtime.app import IranRuntime


def make_runtime(root):
    config = json.loads((Path(__file__).parents[1] / "config.json").read_text(encoding="utf-8-sig"))
    config["language_engine"]["enabled"] = False
    (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
    return IranRuntime(root)


@pytest.mark.parametrize("value", [None, False, {"ok": False, "error": "fixture"},
                                    {"ok": True}, {"files": 3, "by_extension": {".py": 1}},
                                    {"files": True, "by_extension": {".py": 1}}])
def test_invalid_summary_not_verified(value):
    assert not verify_read_result("project_summary", value)[0]


def test_actual_empty_observation_is_distinct_from_failure():
    assert verify_read_result("project_summary", {"files": 0, "by_extension": {}})[0]
    assert verify_read_result("project_files", [])[0]
    assert not verify_read_result("project_files", ["../private.txt"])[0]
    assert not verify_read_result("project_files", {"ok": True})[0]
    assert verify_read_result("memory_search", [])[0]


def test_failure_never_advances_then_recovery_and_restart(tmp_path, monkeypatch):
    r = make_runtime(tmp_path)
    goal = r.goals.add("inspect project structure")
    old = r.registry.run
    try:
        for result in ({"ok": False, "error": "disk"}, {"ok": True}, False, None):
            monkeypatch.setattr(r.registry, "run", lambda *args, **kwargs: result)
            report = r.autonomous_supervisor_step()
            assert not report["verified"]
            assert report["long_horizon"]["step"] == 0
            assert report["long_horizon"]["status"] == "reassess"
            assert not report["learning"]["purposeful"]
        def throws(*args, **kwargs):
            raise OSError("temporary fixture")
        monkeypatch.setattr(r.registry, "run", throws)
        assert r.autonomous_supervisor_step()["long_horizon"]["step"] == 0
        monkeypatch.setattr(r.registry, "run", old)
        assert r.autonomous_supervisor_step()["long_horizon"]["step"] == 1
        assert r.autonomous_supervisor_step()["long_horizon"]["step"] == 2
    finally:
        r.close()
    r = IranRuntime(tmp_path)
    try:
        def mismatched(action, **kwargs):
            return ["a.py"] if action == "project_files" else {"files": 2, "by_extension": {".py": 2}}
        old = r.registry.run
        monkeypatch.setattr(r.registry, "run", mismatched)
        report = r.autonomous_supervisor_step()
        assert report["long_horizon"]["step"] == 2
        assert report["long_horizon"]["last"]["reason"] == "inventory_summary_mismatch"
        monkeypatch.setattr(r.registry, "run", old)
        for expected_step in (3, 4, 5):
            report = r.autonomous_supervisor_step()
            assert report["long_horizon"]["step"] == expected_step
        result = report["long_horizon"]["report"]
        assert result["verified"] and result["files"] == sum(result["by_extension"].values())
        assert next(g for g in r.goals.list() if g["id"] == goal["id"])["status"] == "completed"
    finally:
        r.close()


def test_unsupported_write_goal_cannot_be_completed_by_project_reads(tmp_path):
    r = make_runtime(tmp_path)
    try:
        goal = r.goals.add("یک برنامه جدید بساز")
        for _ in range(6):
            report = r.autonomous_supervisor_step()
            assert report["long_horizon"]["status"] == "unsupported"
            assert report["long_horizon"]["step"] == 0
            assert report["long_horizon"]["report"] is None
        assert next(g for g in r.goals.list() if g["id"] == goal["id"])["status"] != "completed"
    finally:
        r.close()


def test_legacy_counter_cannot_complete_active_goal(tmp_path):
    r = make_runtime(tmp_path)
    try:
        goal = r.goals.add("بررسی ساختار پروژه")
        path = r.autonomous_supervisor.goal_runner.path
        path.write_text(json.dumps({str(goal["id"]): {"step": 5, "status": "completed"}}))
        report = r.autonomous_supervisor_step()
        assert report["long_horizon"]["step"] == 1
        assert report["long_horizon"]["status"] == "running"
        assert r.goals.list(status="active")
    finally:
        r.close()


def test_memory_read_gets_query_and_permissions_remain_enforced(tmp_path, monkeypatch):
    r = make_runtime(tmp_path)
    try:
        receipt = run_verified_read(r, "memory_search", query="موضوع")
        assert receipt["verified"]
        assert not run_verified_read(r, "save_note")["verified"]
        monkeypatch.setattr(r.policy, "allows", lambda *a, **k: False)
        assert run_verified_read(r, "project_files")["reason"] == "read_permission_denied"
    finally:
        r.close()



def test_explicit_chat_command_real_inspection_and_failed_receipt(tmp_path, monkeypatch):
    r = make_runtime(tmp_path)
    try:
        # No background supervisor or arbitrary tool execution is required.
        old = r.registry.run
        monkeypatch.setattr(r.registry, "run", lambda *a, **k: {"ok": False})
        first = json.loads(r.handle("/inspect-project"))
        assert not first["verified"] and first["step"] == 0
        monkeypatch.setattr(r.registry, "run", old)
        second = json.loads(r.handle("/inspect-project"))
        assert second["goal_id"] == first["goal_id"]
        assert second["verified"] and second["step"] == 5
        assert second["report"]["files"] == sum(second["report"]["by_extension"].values())
    finally:
        r.close()
