"""Atomic audit/pending persistence for llm-eval (atomic-write pattern).

Env overrides (test-friendly, no effect on defaults in prod):
  LLM_EVAL_POLICY  - reserved policy path override
  LLM_EVAL_PENDING - pending JSON path
  LLM_EVAL_AUDIT   - audit JSONL path
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from datetime import datetime, timezone
from typing import Any, Dict

os.umask(0o077)

DEFAULT_PENDING = os.path.join(tempfile.gettempdir(), "llm_eval_pending.json")
DEFAULT_AUDIT = os.path.join(tempfile.gettempdir(), "llm_eval_audit.jsonl")
DEFAULT_POLICY = os.path.join(tempfile.gettempdir(), "llm_eval_policy.json")


def _paths() -> Dict[str, str]:
    return {
        "policy": os.environ.get("LLM_EVAL_POLICY", DEFAULT_POLICY),
        "pending": os.environ.get("LLM_EVAL_PENDING", DEFAULT_PENDING),
        "audit": os.environ.get("LLM_EVAL_AUDIT", DEFAULT_AUDIT),
    }


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_json(path: str, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            return data if isinstance(data, dict) else default
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def save_json_atomic(path: str, data: Any) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = "%s.tmp-%d-%d" % (path, os.getpid(), time.time_ns())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def append_audit(entry: Dict[str, Any], audit_path: str | None = None) -> str:
    path = audit_path or _paths()["audit"]
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def record_event(
    action: str,
    decision: str,
    reason: str = "",
    *,
    req_id: str | None = None,
    summary: str | None = None,
    target: str | None = None,
    extra: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    entry: Dict[str, Any] = {
        "ts": now_iso(),
        "req_id": req_id,
        "action": action,
        "summary": summary,
        "target": target,
        "decision": decision,
        "reason": reason,
    }
    if extra:
        for k, v in extra.items():
            if k not in entry:
                entry[k] = v
    append_audit(entry)
    return entry


def set_pending(req_id: str, payload: Dict[str, Any], pending_path: str | None = None) -> str:
    path = pending_path or _paths()["pending"]
    pending = load_json(path, {})
    pending[req_id] = payload
    save_json_atomic(path, pending)
    return path


def clear_pending(req_id: str, pending_path: str | None = None) -> str:
    path = pending_path or _paths()["pending"]
    pending = load_json(path, {})
    pending.pop(req_id, None)
    save_json_atomic(path, pending)
    return path
