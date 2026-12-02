import importlib
import sys
import types

from llm_eval.otel import get_endpoint, live_run_span, live_step_span, set_span_status


def test_default_endpoint(monkeypatch):
    monkeypatch.delenv("PHOENIX_OTLP_ENDPOINT", raising=False)
    assert get_endpoint() == "http://127.0.0.1:6006/v1/traces"


def test_env_endpoint_override(monkeypatch):
    monkeypatch.setenv("PHOENIX_OTLP_ENDPOINT", "http://127.0.0.1:9999/v1/traces")
    assert get_endpoint() == "http://127.0.0.1:9999/v1/traces"


def test_fail_open_when_opentelemetry_missing(monkeypatch):
    real_import = __builtins__["__import__"] if isinstance(__builtins__, dict) else __builtins__.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("opentelemetry"):
            raise ImportError("no otel")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", fake_import)
    with live_run_span("llm_eval.test", project="p") as (tracer, span):
        assert tracer is None and span is None
        with live_step_span(tracer, "step") as step:
            assert step is None
        set_span_status(span, "ok")  # no-op


def test_fail_open_when_exporter_raises(monkeypatch):
    # Build fake opentelemetry modules that raise on exporter usage.
    pkg = types.ModuleType("opentelemetry")
    trace_mod = types.ModuleType("opentelemetry.trace")

    class DummySpan:
        def set_attribute(self, *a, **k):
            return None

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    class DummyTracer:
        def start_as_current_span(self, *a, **k):
            return DummySpan()

    def get_tracer(name):
        return DummyTracer()

    def set_tracer_provider(p):
        return None

    def get_tracer_provider():
        return None

    trace_mod.get_tracer = get_tracer
    trace_mod.set_tracer_provider = set_tracer_provider
    trace_mod.get_tracer_provider = get_tracer_provider

    sdk = types.ModuleType("opentelemetry.sdk")
    sdk_trace = types.ModuleType("opentelemetry.sdk.trace")

    class TracerProvider:
        def __init__(self, *a, **k):
            pass

        def add_span_processor(self, p):
            raise RuntimeError("boom")

        def force_flush(self, *a, **k):
            raise RuntimeError("boom")

    class SimpleSpanProcessor:
        def __init__(self, *a, **k):
            pass

    sdk_trace.TracerProvider = TracerProvider
    sdk_trace.export = types.ModuleType("opentelemetry.sdk.trace.export")
    sdk_trace.export.SimpleSpanProcessor = SimpleSpanProcessor

    sdk_resources = types.ModuleType("opentelemetry.sdk.resources")
    class Resource:
        @staticmethod
        def create(attrs):
            return attrs
    sdk_resources.Resource = Resource

    exporter_pkg = types.ModuleType("opentelemetry.exporter")
    exporter_otlp = types.ModuleType("opentelemetry.exporter.otlp")
    exporter_proto = types.ModuleType("opentelemetry.exporter.otlp.proto")
    exporter_http = types.ModuleType("opentelemetry.exporter.otlp.proto.http")
    exporter_trace = types.ModuleType("opentelemetry.exporter.otlp.proto.http.trace_exporter")

    class OTLPSpanExporter:
        def __init__(self, *a, **k):
            raise RuntimeError("down")

    exporter_trace.OTLPSpanExporter = OTLPSpanExporter

    mods = {
        "opentelemetry": pkg,
        "opentelemetry.trace": trace_mod,
        "opentelemetry.sdk": sdk,
        "opentelemetry.sdk.trace": sdk_trace,
        "opentelemetry.sdk.trace.export": sdk_trace.export,
        "opentelemetry.sdk.resources": sdk_resources,
        "opentelemetry.exporter": exporter_pkg,
        "opentelemetry.exporter.otlp": exporter_otlp,
        "opentelemetry.exporter.otlp.proto": exporter_proto,
        "opentelemetry.exporter.otlp.proto.http": exporter_http,
        "opentelemetry.exporter.otlp.proto.http.trace_exporter": exporter_trace,
    }
    for k, v in mods.items():
        monkeypatch.setitem(sys.modules, k, v)

    # Should not raise even though exporter setup fails.
    with live_run_span("llm_eval.test", project="p") as (tracer, span):
        # tracer may be DummyTracer or None depending on fail-open path; either is acceptable
        with live_step_span(tracer, "step") as step:
            set_span_status(step, "ok")
        set_span_status(span, "ok")
