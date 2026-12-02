"""Fail-open OTLP tracing for llm-eval.

Never blocks eval execution. Missing opentelemetry, exporter failures,
or Phoenix down => no-op spans.
"""
from __future__ import annotations

import contextlib
import os
import time
from typing import Any

DEFAULT_ENDPOINT = "http://127.0.0.1:6006/v1/traces"
OTEL_TIMEOUT_S = 2
FORCE_FLUSH_MS = 2000


def get_endpoint() -> str:
    try:
        ep = os.environ.get("PHOENIX_OTLP_ENDPOINT", DEFAULT_ENDPOINT)
        return ep if ep else DEFAULT_ENDPOINT
    except Exception:
        return DEFAULT_ENDPOINT


def _safe_str(value: Any, limit: int = 500) -> str:
    try:
        s = str(value)
    except Exception:
        return "?"
    if len(s) > limit:
        s = s[:limit]
    return s


def _build_provider():
    try:
        from opentelemetry import trace as _ot
        from opentelemetry.sdk.trace import TracerProvider as _TP
        from opentelemetry.sdk.trace.export import SimpleSpanProcessor as _SSP
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter as _OTLP

        try:
            from opentelemetry.sdk.resources import Resource as _Res

            provider = _TP(resource=_Res.create({"service.name": "llm-eval-ci"}))
        except Exception:
            provider = _TP()
        try:
            provider.add_span_processor(_SSP(_OTLP(endpoint=get_endpoint(), timeout=OTEL_TIMEOUT_S)))
        except Exception:
            pass
        try:
            _ot.set_tracer_provider(provider)
        except Exception:
            try:
                provider = _ot.get_tracer_provider()
            except Exception:
                pass
        try:
            tracer = _ot.get_tracer("llm-eval-ci")
        except Exception:
            return None, None
        return provider, tracer
    except Exception:
        return None, None


def _flush(provider: Any) -> None:
    try:
        if provider is not None and hasattr(provider, "force_flush"):
            provider.force_flush(timeout_millis=FORCE_FLUSH_MS)
    except Exception:
        pass


@contextlib.contextmanager
def live_run_span(name: str, *, project: str = "", mode: str = ""):
    provider, tracer = None, None
    try:
        built = _build_provider()
        if isinstance(built, tuple) and len(built) == 2:
            provider, tracer = built
    except Exception:
        provider, tracer = None, None
    if tracer is None:
        yield (None, None)
        return
    attrs = {
        "flow.project": _safe_str(project or "llm-eval-ci", 200),
        "flow.phase": "run",
        "flow.status": "started",
        "eval.mode": _safe_str(mode, 50),
    }
    span_cm = None
    span = None
    try:
        span_cm = tracer.start_as_current_span(_safe_str(name, 100), attributes=attrs)
        span = span_cm.__enter__()
    except Exception:
        yield (None, None)
        return
    try:
        yield (tracer, span)
    except BaseException:
        try:
            span_cm.__exit__(*__import__("sys").exc_info())
        except Exception:
            pass
        _flush(provider)
        raise
    else:
        try:
            try:
                span.set_attribute("flow.status", "completed")
            except Exception:
                pass
            span_cm.__exit__(None, None, None)
        except Exception:
            pass
        _flush(provider)


@contextlib.contextmanager
def live_step_span(tracer: Any, step_name: str, extra_attrs: dict[str, Any] | None = None):
    if tracer is None:
        yield None
        return
    start = time.monotonic()
    attrs = {"flow.phase": _safe_str(step_name, 100), "flow.status": "started"}
    try:
        if extra_attrs:
            for k, v in extra_attrs.items():
                try:
                    if isinstance(v, bool) or isinstance(v, (int, float)):
                        attrs[str(k)] = v
                    else:
                        attrs[str(k)] = _safe_str(v)
                except Exception:
                    continue
    except Exception:
        pass
    try:
        span_cm = tracer.start_as_current_span("llm_eval." + str(step_name), attributes=attrs)
        span = span_cm.__enter__()
    except Exception:
        yield None
        return
    try:
        yield span
    except BaseException:
        try:
            span.set_attribute("duration_ms", int((time.monotonic() - start) * 1000))
        except Exception:
            pass
        try:
            span_cm.__exit__(*__import__("sys").exc_info())
        except Exception:
            pass
        raise
    else:
        try:
            span.set_attribute("duration_ms", int((time.monotonic() - start) * 1000))
        except Exception:
            pass
        try:
            span_cm.__exit__(None, None, None)
        except Exception:
            pass


def set_span_status(span: Any, status: str, details: str = "") -> None:
    if span is None:
        return
    try:
        span.set_attribute("flow.status", _safe_str(status, 100))
        span.set_attribute("status", _safe_str(status, 100))
        if details:
            span.set_attribute("details", _safe_str(details, 500))
    except Exception:
        pass
