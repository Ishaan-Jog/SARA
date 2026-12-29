"""Langfuse tracing: one trace per complaint run and per intake preview,
holding IDs, codes, scores and counts only - never complaint text or names.

Spans are captured in memory, so these tests never reach Langfuse Cloud."""
import json
from types import SimpleNamespace

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app import observability
from app.ai.extraction import extract_complaint
from app.orchestration.orchestrator import process_batch
from tests.test_api import register_citizen, test_env  # noqa: F401
from tests.test_backend_core import deps_for, fetch, seed_official_data, submit
from tests.test_intake_catalog import OFFICIAL, fake_client

SECRET_TEXT = "Water pipeline leaking near the bus stand road by Ramesh Patil."


_EXPORTER = InMemorySpanExporter()
_CLIENT = None


def _test_client():
    """Langfuse keeps one exporter per public key, so tests share one client."""
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = observability.configure(public_key="pk-lf-test", secret_key="sk-lf-test",
                                          base_url="http://127.0.0.1:9", span_exporter=_EXPORTER,
                                          flush_at=1, tracing_enabled=True)
    return _CLIENT


@pytest.fixture
def spans(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_TRACES", "true")
    monkeypatch.setenv("LANGFUSE_PROJECT_ID", "proj-test")
    client = _test_client()
    client.flush()
    _EXPORTER.clear()
    observability.use_client(client)

    def finished():
        client.flush()
        return list(_EXPORTER.get_finished_spans())

    yield finished
    observability.use_client(None)


def attrs_text(span_list) -> str:
    return json.dumps([dict(s.attributes or {}) for s in span_list], default=str).lower()


def by_name(span_list):
    return {s.name: s for s in span_list}


# ------------------------------------------------------------------ helpers

def test_mask_redacts_personal_data_recursively():
    masked = observability.mask(data={"note": "call 9876543210 or a@b.com", "items": ["pin 431801 ok"]})
    flat = json.dumps(masked)
    assert "9876543210" not in flat and "a@b.com" not in flat


def test_disabled_without_keys_is_a_noop(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    observability._configured = False
    observability._client = None
    try:
        with observability.trace("x", trace_name="x") as (root, info):
            observability.record(root, output={"ok": True})
            with observability.observe("child") as child:
                observability.record(child, output=1)
        assert info == {}
        observability.flush()
    finally:
        observability.use_client(None)


def test_spans_nest_across_worker_threads(spans):
    """Production runs the four analyses with asyncio.to_thread."""
    import asyncio

    def analysis(name):
        with observability.observe(name, as_type="tool"):
            return name

    async def gather():
        return await asyncio.gather(*(asyncio.to_thread(analysis, n) for n in ("a1", "a2", "a3")))

    with observability.trace("root", trace_name="t"):
        asyncio.run(gather())
    names = by_name(spans())
    for child in ("a1", "a2", "a3"):
        assert names[child].parent.span_id == names["root"].context.span_id
        assert names[child].context.trace_id == names["root"].context.trace_id


# ------------------------------------------------------------------ orchestration

def test_routine_run_is_one_trace_without_text_or_names(test_env, spans):
    client, connection = test_env
    seed_official_data(connection)
    citizen = register_citizen(client, "trace_citizen")
    complaint = submit(client, citizen, "C003", description=SECRET_TEXT)
    deps, _ = deps_for(connection)
    assert [d["status"] for d in process_batch(deps)] == ["completed"]

    found = spans()
    names = by_name(found)
    for expected in ("sara-complaint-workflow", "policy-gate", "embedding", "case-memory",
                     "case-memory-recommendation", "duplicate-detection", "sla-intelligence",
                     "recurrence", "decision", "actions"):
        assert expected in names, expected
    assert len({s.context.trace_id for s in found}) == 1

    root = names["sara-complaint-workflow"]
    for name in ("case-memory", "duplicate-detection", "sla-intelligence", "recurrence"):
        assert names[name].parent.span_id == root.context.span_id, name
    assert names["case-memory-recommendation"].parent.span_id == names["case-memory"].context.span_id

    generation = names["case-memory-recommendation"].attributes
    assert generation["langfuse.observation.type"] == "generation"
    assert generation["langfuse.observation.model.name"] == "test-model"
    assert names["embedding"].attributes["langfuse.observation.type"] == "embedding"
    assert names["policy-gate"].attributes["langfuse.observation.type"] == "guardrail"
    assert root.attributes.get("langfuse.trace.public") is True

    text_dump = attrs_text(found)
    for leak in ("pipeline leaking", "ramesh", "patil", "trace_citizen", "civic complaint report"):
        assert leak not in text_dump, leak

    result = fetch(connection, "SELECT result FROM agent_runs WHERE complaint_id = :id",
                   id=complaint["id"])[0]["result"]
    assert result["trace"]["trace_id"] == format(root.context.trace_id, "032x")
    assert result["trace"]["url"].endswith(f"/project/proj-test/traces/{result['trace']['trace_id']}")


def test_restricted_run_traces_policy_but_no_ai(test_env, spans):
    client, connection = test_env
    seed_official_data(connection)
    citizen = register_citizen(client, "trace_restricted")
    submit(client, citizen, "C017", description="My supervisor harasses me at the ration office daily.")
    deps, _ = deps_for(connection)
    assert [d["status"] for d in process_batch(deps)] == ["needs_review"]

    names = by_name(spans())
    assert names["policy-gate"].attributes["langfuse.observation.output"].count("RESTRICTED_REVIEW") == 1
    for absent in ("embedding", "case-memory", "case-memory-recommendation"):
        assert absent not in names, absent
    assert "harass" not in attrs_text(names.values())


def test_tracing_failure_never_breaks_a_run(test_env, monkeypatch):
    class Broken:
        def start_as_current_observation(self, **_):
            raise RuntimeError("langfuse down")

        def flush(self):
            raise RuntimeError("langfuse down")

    observability.use_client(Broken())
    try:
        client, connection = test_env
        seed_official_data(connection)
        submit(client, register_citizen(client, "trace_broken"), "C003")
        deps, _ = deps_for(connection)
        assert [d["status"] for d in process_batch(deps)] == ["completed"]
    finally:
        observability.use_client(None)


# ------------------------------------------------------------------ intake

def test_intake_extraction_is_a_generation_with_usage(spans):
    fake = fake_client("C003")
    original = fake.responses.parse.side_effect

    def with_usage(**kwargs):
        response = original(**kwargs)
        response.usage = SimpleNamespace(input_tokens=812, output_tokens=96)
        return response

    fake.responses.parse.side_effect = with_usage
    draft = extract_complaint(SECRET_TEXT, fake, "gpt-test", categories=list(OFFICIAL))
    assert draft.category_code == "C003"

    found = spans()
    generation = by_name(found)["intake-extraction"].attributes
    assert generation["langfuse.observation.type"] == "generation"
    assert generation["langfuse.observation.model.name"] == "gpt-test"
    assert json.loads(generation["langfuse.observation.usage_details"]) == {"input": 812, "output": 96}
    assert '"category_code": "C003"' in generation["langfuse.observation.output"]
    assert "pipeline" not in attrs_text(found) and "ramesh" not in attrs_text(found)
