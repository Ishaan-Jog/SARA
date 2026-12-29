"""Langfuse tracing for SARA (mandatory observability).

Off unless LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set, so tests and
local runs behave exactly as before. When on, every agent run becomes one trace:

  sara-complaint-workflow (agent)
  ├── policy-gate (guardrail)
  ├── embedding (embedding)
  ├── case-memory (retriever)
  │   └── case-memory-recommendation (generation)
  ├── duplicate-detection (tool)
  ├── sla-intelligence (evaluator)
  ├── recurrence (tool)
  ├── decision (chain)
  └── actions (tool)

Privacy rules (CONTEXT.md): traces carry IDs, codes, counts, scores, model
names and policy reasons only, never complaint text, names or exact
addresses. `mask` is a second line of defence that redacts phone numbers,
emails and ID numbers from anything that reaches Langfuse.

Environment:
  LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY   enable tracing
  LANGFUSE_BASE_URL       default https://cloud.langfuse.com (EU)
  LANGFUSE_PUBLIC_TRACES  "true" makes each trace viewable via its link
  LANGFUSE_SESSION_ID     groups traces; share this session for the submission
  LANGFUSE_ENVIRONMENT    default "development"
"""
from __future__ import annotations

import os
from contextlib import contextmanager

from app.policy import redact_personal_data

DEFAULT_SESSION = "sara-demo"
_client = None
_configured = False


class _Noop:
    """Stand-in observation when tracing is off or unavailable."""
    def update(self, **_kwargs):
        pass

    def set_trace_as_public(self):
        pass


NOOP = _Noop()


def mask(*, data, **_kwargs):
    """Redact personal data from every value sent to Langfuse."""
    if isinstance(data, str):
        return redact_personal_data(data)
    if isinstance(data, dict):
        return {key: mask(data=value) for key, value in data.items()}
    if isinstance(data, (list, tuple)):
        return [mask(data=value) for value in data]
    return data


def _keys_present() -> bool:
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


def public_traces() -> bool:
    return os.getenv("LANGFUSE_PUBLIC_TRACES", "").strip().lower() in ("1", "true", "yes")


def configure(**overrides):
    """Create the Langfuse client. `overrides` lets tests inject an exporter."""
    from langfuse import Langfuse

    settings = dict(
        public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
        secret_key=os.getenv("LANGFUSE_SECRET_KEY"),
        base_url=os.getenv("LANGFUSE_BASE_URL", "https://cloud.langfuse.com"),
        environment=os.getenv("LANGFUSE_ENVIRONMENT", "development"),
        release=os.getenv("VERSION"),
        mask=mask,
    )
    settings.update(overrides)
    return Langfuse(**settings)


def get_client():
    global _client, _configured
    if not _configured:
        _configured = True
        if _keys_present():
            try:
                _client = configure()
            except Exception as exc:  # noqa: BLE001 - tracing must never break the app
                print(f"Langfuse disabled: {type(exc).__name__}")
                _client = None
    return _client


def use_client(client) -> None:
    """Install a specific client (tests) or None to switch tracing off."""
    global _client, _configured
    _client, _configured = client, True


def record(observation, **fields) -> None:
    """Update an observation; tracing errors are swallowed."""
    try:
        observation.update(**fields)
    except Exception:  # noqa: BLE001
        pass


@contextmanager
def observe(name: str, *, as_type: str = "span", input=None, metadata=None, model: str | None = None):
    """One observation nested under whatever is current. Exceptions inside the
    block propagate normally (and are marked on the observation)."""
    client = get_client()
    if client is None:
        yield NOOP
        return
    options = dict(name=name, as_type=as_type, input=input, metadata=metadata)
    if model and as_type in ("generation", "embedding"):
        options["model"] = model
    try:
        manager = client.start_as_current_observation(**options)
        observation = manager.__enter__()
    except Exception:  # noqa: BLE001
        yield NOOP
        return
    try:
        yield observation
    except BaseException as exc:
        if not manager.__exit__(type(exc), exc, exc.__traceback__):
            raise
    else:
        manager.__exit__(None, None, None)


@contextmanager
def trace(name: str, *, trace_name: str, as_type: str = "agent", input=None, metadata=None,
          model: str | None = None, tags: list[str] | None = None):
    """Root observation of a new trace, grouped into the demo session."""
    client = get_client()
    if client is None:
        yield NOOP, {}
        return
    from langfuse import propagate_attributes

    with observe(name, as_type=as_type, input=input, metadata=metadata, model=model) as root:
        with propagate_attributes(session_id=os.getenv("LANGFUSE_SESSION_ID", DEFAULT_SESSION),
                                  tags=tags or ["sara"], trace_name=trace_name):
            info = _trace_info(client, root)
            yield root, info


def _trace_info(client, root) -> dict:
    info = {}
    try:
        info["trace_id"] = client.get_current_trace_id()
        if public_traces():
            root.set_trace_as_public()
            info["public"] = True
            base = os.getenv("LANGFUSE_BASE_URL", "https://cloud.langfuse.com").rstrip("/")
            project = os.getenv("LANGFUSE_PROJECT_ID")
            if project and info["trace_id"]:
                info["url"] = f"{base}/project/{project}/traces/{info['trace_id']}"
    except Exception:  # noqa: BLE001
        pass
    return info


def flush() -> None:
    client = get_client()
    if client is not None:
        try:
            client.flush()
        except Exception:  # noqa: BLE001
            pass
