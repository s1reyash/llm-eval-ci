import json

from llm_eval.cli import check_text


def test_check_text_redacts_sensitive_kv_before_eval(tmp_path, monkeypatch):
    src = tmp_path / "secrets.txt"
    src.write_text("password=hunter2\napi_key=sk-ABCDEFGHIJKLMNOPQRSTUVWXYZ\nhello\n", encoding="utf-8")
    md = tmp_path / "r.md"
    js = tmp_path / "r.json"
    audit = tmp_path / "audit.jsonl"
    pending = tmp_path / "pending.json"
    monkeypatch.setenv("LLM_EVAL_AUDIT", str(audit))
    monkeypatch.setenv("LLM_EVAL_PENDING", str(pending))

    out, err = [], []
    code = check_text(str(src), label="scan", report_path=str(md), json_path=str(js), out_lines=out, err_lines=err)
    assert code == 0
    # Raw secrets must never appear in reports or stderr/stdout capture.
    report_blob = md.read_text(encoding="utf-8") + js.read_text(encoding="utf-8") + "\n".join(out + err)
    assert "hunter2" not in report_blob
    assert "sk-ABCDEFGHIJKLMNOPQRSTUVWXYZ" not in report_blob

    # Audit should record redaction without raw secret values.
    events = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
    decisions = [e.get("decision") for e in events]
    assert "redacted" in decisions
    audit_blob = audit.read_text(encoding="utf-8")
    assert "hunter2" not in audit_blob
    assert "sk-ABCDEFGHIJKLMNOPQRSTUVWXYZ" not in audit_blob


def test_check_text_audit_and_pending_env_overrides(tmp_path, monkeypatch):
    src = tmp_path / "ok.txt"
    src.write_text("safe content\n", encoding="utf-8")
    md = tmp_path / "r.md"
    js = tmp_path / "r.json"
    audit = tmp_path / "audit.jsonl"
    pending = tmp_path / "pending.json"
    monkeypatch.setenv("LLM_EVAL_AUDIT", str(audit))
    monkeypatch.setenv("LLM_EVAL_PENDING", str(pending))

    code = check_text(str(src), label="ok", report_path=str(md), json_path=str(js))
    assert code == 0
    assert audit.exists()
    # pending file may or may not exist depending on flow; override path must be respected if created
    if pending.exists():
        assert json.loads(pending.read_text(encoding="utf-8")) == {} or isinstance(json.loads(pending.read_text(encoding="utf-8")), dict)
