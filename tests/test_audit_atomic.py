import json
import os
import stat
import threading

from llm_eval.audit import append_audit, clear_pending, load_json, record_event, save_json_atomic, set_pending


def test_save_json_atomic_creates_file_0600(tmp_path):
    path = tmp_path / "pending.json"
    save_json_atomic(str(path), {"a": 1})
    assert json.loads(path.read_text(encoding="utf-8")) == {"a": 1}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert list(tmp_path.glob("pending.json.tmp-*")) == []


def test_save_json_atomic_overwrites_atomically(tmp_path):
    path = tmp_path / "pending.json"
    save_json_atomic(str(path), {"v": 1})
    save_json_atomic(str(path), {"v": 2, "nested": {"ok": True}})
    assert json.loads(path.read_text(encoding="utf-8")) == {"v": 2, "nested": {"ok": True}}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_append_audit_jsonl_0600(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    append_audit({"ts": "t1", "action": "run", "decision": "pass"}, str(audit_path))
    append_audit({"ts": "t2", "action": "run", "decision": "fail"}, str(audit_path))
    lines = audit_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["decision"] == "pass"
    assert json.loads(lines[1])["decision"] == "fail"
    assert stat.S_IMODE(audit_path.stat().st_mode) == 0o600


def test_env_overrides_for_paths(tmp_path, monkeypatch):
    pending = tmp_path / "p.json"
    audit = tmp_path / "a.jsonl"
    monkeypatch.setenv("LLM_EVAL_PENDING", str(pending))
    monkeypatch.setenv("LLM_EVAL_AUDIT", str(audit))
    set_pending("req1", {"status": "pending"})
    assert load_json(str(pending), {})["req1"]["status"] == "pending"
    record_event("check-text", "pass", "ok", req_id="req1")
    rows = [json.loads(l) for l in audit.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["action"] == "check-text"
    clear_pending("req1")
    assert load_json(str(pending), {}) == {}
    assert stat.S_IMODE(pending.stat().st_mode) == 0o600
    assert stat.S_IMODE(audit.stat().st_mode) == 0o600


def test_save_json_atomic_concurrent_last_write_wins(tmp_path):
    path = tmp_path / "pending.json"
    errors = []

    def writer(i):
        try:
            save_json_atomic(str(path), {"i": i})
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "i" in data
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
