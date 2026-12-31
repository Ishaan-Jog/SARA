"""Voice input: turn a short browser recording into text for intake.

The audio is sent to OpenAI and then discarded; nothing is stored. The
returned text goes back to the citizen to review and edit, and only then
to POST /intake/extract. Langfuse records size, format, duration and
usage only, never the transcript.
"""
import os

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    OpenAI,
    RateLimitError,
)

from app import observability
from app.ai.llm import LLMError

DEFAULT_TRANSCRIBE_MODEL = "gpt-transcribe"
MAX_AUDIO_BYTES = 10 * 1024 * 1024  # OpenAI allows 25 MB; a complaint needs far less

# Formats OpenAI accepts. Browsers record webm (Chrome, Firefox, Edge) or mp4 (Safari).
EXTENSION_BY_TYPE = {
    "audio/webm": "webm", "video/webm": "webm",
    "audio/mp4": "mp4", "video/mp4": "mp4", "audio/x-m4a": "m4a", "audio/m4a": "m4a",
    "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/mpga": "mpga",
    "audio/wav": "wav", "audio/x-wav": "wav", "audio/wave": "wav",
}
ALLOWED_EXTENSIONS = {"mp3", "mp4", "mpeg", "mpga", "m4a", "wav", "webm"}


# The interface language the citizen chose, as a hint for the transcriber.
# Marathi and Hindi speakers often mix in English, so English stays in the hint.
LANGUAGE_HINTS = {"en": ["en"], "hi": ["hi", "en"], "mr": ["mr", "en"]}


class AudioRejected(ValueError):
    """The upload is not usable audio (empty, too large or unsupported)."""


def transcribe_model() -> str:
    return os.getenv("OPENAI_TRANSCRIBE_MODEL", DEFAULT_TRANSCRIBE_MODEL)


def audio_extension(filename: str | None, content_type: str | None) -> str:
    """Pick a supported extension from the MIME type (codecs ignored) or file name."""
    base_type = (content_type or "").split(";")[0].strip().lower()
    if base_type in EXTENSION_BY_TYPE:
        return EXTENSION_BY_TYPE[base_type]
    suffix = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    if suffix in ALLOWED_EXTENSIONS:
        return suffix
    raise AudioRejected("Unsupported audio format. Use webm, mp4, m4a, mp3 or wav.")


def language_options(model: str, language: str | None) -> dict:
    """gpt-transcribe takes a list of likely languages; older models take one."""
    hint = LANGUAGE_HINTS.get(language or "")
    if not hint:
        return {}
    if model.startswith(("gpt-transcribe", "gpt-live-transcribe")):
        return {"languages": hint}
    return {"language": hint[0]}


def transcribe_audio(audio: bytes, *, filename: str | None, content_type: str | None,
                     client: OpenAI, model: str, language: str | None = None) -> dict:
    if not audio:
        raise AudioRejected("The recording is empty.")
    if len(audio) > MAX_AUDIO_BYTES:
        raise AudioRejected("The recording is too long. Please keep it under about 5 minutes.")
    extension = audio_extension(filename, content_type)

    with observability.trace(
        "voice-transcription", trace_name="voice-intake", as_type="generation", model=model,
        tags=["sara", "intake", "voice"],
        input={"audio_bytes": len(audio), "format": extension, "language_hint": language},
    ) as (generation, _info):
        try:
            result = client.audio.transcriptions.create(
                model=model,
                file=(f"complaint.{extension}", audio, content_type or f"audio/{extension}"),
                **language_options(model, language),
            )
        except AuthenticationError as exc:
            raise LLMError("OpenAI authentication failed") from exc
        except RateLimitError as exc:
            raise LLMError("OpenAI rate limit exceeded") from exc
        except APITimeoutError as exc:
            raise LLMError("OpenAI request timed out") from exc
        except APIConnectionError as exc:
            raise LLMError("OpenAI connection error") from exc
        except APIStatusError as exc:
            if exc.status_code == 400:
                raise AudioRejected("The audio could not be read. Please record again.") from exc
            raise LLMError(f"OpenAI API returned HTTP {exc.status_code}") from exc

        text = (getattr(result, "text", "") or "").strip()
        languages = [getattr(item, "code", item) for item in (getattr(result, "languages", None) or [])]
        observability.record(generation, output={
            "characters": len(text), "languages": languages, "empty": not text})
        usage = getattr(result, "usage", None)
        if getattr(usage, "input_tokens", None) is not None:
            observability.record(generation, usage_details={
                "input": usage.input_tokens, "output": getattr(usage, "output_tokens", 0) or 0})
        return {"text": text, "languages": languages}
