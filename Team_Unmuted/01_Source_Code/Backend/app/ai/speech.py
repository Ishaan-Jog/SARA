"""Read SARA's own interface messages aloud (fallback when the browser has no
voice for the citizen's language). Only short interface text is accepted; the
audio is returned once and never stored. Langfuse records length and language,
never the text.

OpenAI lists gpt-4o-mini-tts as deprecated (shutdown announced for 2027-01-06),
so the model is configurable via OPENAI_TTS_MODEL. The browser's own voices are
the first choice in the frontend.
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

MAX_SPEECH_CHARS = 600
LANGUAGE_NAMES = {"en": "Indian English", "hi": "Hindi", "mr": "Marathi"}


def speech_model() -> str:
    return os.getenv("OPENAI_TTS_MODEL", "gpt-4o-mini-tts")


def speech_voice() -> str:
    return os.getenv("OPENAI_TTS_VOICE", "coral")


def synthesize(text: str, *, language: str, client: OpenAI, model: str, voice: str) -> bytes:
    text = (text or "").strip()
    if not text:
        raise ValueError("Nothing to read aloud.")
    if len(text) > MAX_SPEECH_CHARS:
        raise ValueError("The message is too long to read aloud.")
    name = LANGUAGE_NAMES.get(language, "Indian English")

    with observability.trace(
        "speech-synthesis", trace_name="voice-output", as_type="generation", model=model,
        tags=["sara", "voice"], input={"characters": len(text), "language": language},
    ) as (generation, _info):
        try:
            response = client.audio.speech.create(
                model=model,
                voice=voice,
                input=text,
                instructions=(f"Speak in {name}, clearly, warmly and a little slowly, "
                              "like a helpful public-service assistant talking to an older citizen."),
                response_format="mp3",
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
            raise LLMError(f"OpenAI API returned HTTP {exc.status_code}") from exc
        audio = response.read() if hasattr(response, "read") else bytes(response.content)
        observability.record(generation, output={"audio_bytes": len(audio)})
        return audio
