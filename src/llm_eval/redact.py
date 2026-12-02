"""Secret/PII redaction helpers for llm-eval artifacts.

Values associated with pass/pwd/token/secret/key/otp/cvv/card
must not leak in logs/reports.
"""
from __future__ import annotations

import re
from typing import Any

REDACTED = "<REDACTED>"
SENSITIVE_RE = re.compile(r"pass|pwd|token|secret|key|otp|cvv|card", re.I)

# Conservative credential patterns for scan-before-eval_gate/reporting.
# Avoid over-redacting generic labels like "secret:" that can alter eval verdicts.
_SENSITIVE_KV_RE = re.compile(
    r"(?P<prefix>\b(?:password|passwd|pwd|pass|token|api[_-]?key|apikey|secret[_-]?key|"
    r"private[_-]?key|access[_-]?key|client[_-]?secret|auth[_-]?token|otp|cvv|card(?:[_-]?number)?)\b"
    r"\s*[:=]\s*)"
    r"(?P<value>[^\s,;\"']+)",
    re.I,
)
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._\-+/=]{8,}\b", re.I)
_OPENAIISH_KEY_RE = re.compile(r"\b(?:sk|rk|pk)-[A-Za-z0-9_-]{12,}\b")


def is_sensitive_key(name: str) -> bool:
    return bool(SENSITIVE_RE.search(name or ""))


def redact_string(text: str) -> str:
    if not isinstance(text, str) or not text:
        return text
    redacted = _SENSITIVE_KV_RE.sub(lambda m: m.group("prefix") + REDACTED, text)
    redacted = _BEARER_RE.sub("Bearer " + REDACTED, redacted)
    redacted = _OPENAIISH_KEY_RE.sub(REDACTED, redacted)
    return redacted


def redact_obj(obj: Any, key_hint: str = "") -> Any:
    if is_sensitive_key(key_hint):
        return REDACTED
    if isinstance(obj, dict):
        return {str(k): redact_obj(v, str(k)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact_obj(v, key_hint) for v in obj]
    if isinstance(obj, tuple):
        return tuple(redact_obj(v, key_hint) for v in obj)
    if isinstance(obj, str):
        return redact_string(obj)
    return obj


def scan_text(text: str) -> list[str]:
    """Return redaction class names found in text (no raw secrets)."""
    if not isinstance(text, str) or not text:
        return []
    findings: list[str] = []
    if _SENSITIVE_KV_RE.search(text):
        findings.append("sensitive_kv")
    if _BEARER_RE.search(text):
        findings.append("bearer_token")
    if _OPENAIISH_KEY_RE.search(text):
        findings.append("api_key_like")
    return findings
