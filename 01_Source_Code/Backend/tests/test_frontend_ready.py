"""Frontend support: CORS for the local dev server and voice-to-text intake."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.ai.llm import LLMError
from app.ai.transcription import AudioRejected, audio_extension, transcribe_audio
from tests.test_api import login, register_citizen, test_env  # noqa: F401

FAKE_WEBM = b"\x1aE\xdf\xa3" + b"\x00" * 2048


def fake_openai(text="Bus stand jawal pipeline phutli aahe", languages=("mr",)):
    client = Mock()

    def create(**kwargs):
        client.kwargs = kwargs
        return SimpleNamespace(text=text, languages=[SimpleNamespace(code=c) for c in languages], usage=None)

    client.audio.transcriptions.create.side_effect = create
    return client


def use_openai(monkeypatch, client):
    @contextmanager
    def fake_create_client():
        yield client

    monkeypatch.setattr("app.routers.intake.create_client", fake_create_client)


# ------------------------------------------------------------------ CORS

def test_cors_allows_local_frontend_only(test_env):
    client, _ = test_env
    preflight = {"Access-Control-Request-Method": "POST",
                 "Access-Control-Request-Headers": "authorization,content-type"}
    ok = client.options("/complaints", headers={"Origin": "http://localhost:5173", **preflight})
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-credentials" not in ok.headers

    other = client.options("/complaints", headers={"Origin": "https://evil.example", **preflight})
    assert "access-control-allow-origin" not in other.headers

    plain = client.get("/health")  # requests without an Origin are unaffected
    assert plain.status_code == 200 and "access-control-allow-origin" not in plain.headers


# ------------------------------------------------------------------ transcription unit

@pytest.mark.parametrize("filename,content_type,expected", [
    ("blob", "audio/webm;codecs=opus", "webm"),
    ("blob", "audio/mp4", "mp4"),
    ("note.m4a", "application/octet-stream", "m4a"),
    ("note.wav", None, "wav"),
])
def test_audio_extension_from_browser_types(filename, content_type, expected):
    assert audio_extension(filename, content_type) == expected


def test_rejects_empty_oversized_and_unknown_audio():
    client = fake_openai()
    with pytest.raises(AudioRejected):
        transcribe_audio(b"", filename="a.webm", content_type="audio/webm", client=client, model="m")
    with pytest.raises(AudioRejected):
        transcribe_audio(b"x" * (10 * 1024 * 1024 + 1), filename="a.webm", content_type="audio/webm",
                         client=client, model="m")
    with pytest.raises(AudioRejected):
        transcribe_audio(b"abc", filename="a.txt", content_type="text/plain", client=client, model="m")
    client.audio.transcriptions.create.assert_not_called()


def test_transcribe_sends_named_file_and_returns_text():
    client = fake_openai()
    result = transcribe_audio(FAKE_WEBM, filename="blob", content_type="audio/webm;codecs=opus",
                              client=client, model="gpt-transcribe")
    assert result == {"text": "Bus stand jawal pipeline phutli aahe", "languages": ["mr"]}
    name, data, _type = client.kwargs["file"]
    assert name == "complaint.webm" and data == FAKE_WEBM
    assert client.kwargs["model"] == "gpt-transcribe"


# ------------------------------------------------------------------ endpoint

def test_transcribe_endpoint_for_citizens(test_env, monkeypatch):
    client, _ = test_env
    use_openai(monkeypatch, fake_openai())
    citizen = register_citizen(client, "voice_citizen")
    response = client.post("/intake/transcribe", headers=citizen,
                           files={"audio": ("blob", FAKE_WEBM, "audio/webm;codecs=opus")})
    assert response.status_code == 200, response.text
    assert response.json() == {"text": "Bus stand jawal pipeline phutli aahe", "languages": ["mr"]}


def test_transcribe_endpoint_permissions_and_errors(test_env, monkeypatch):
    client, _ = test_env
    use_openai(monkeypatch, fake_openai())
    audio = {"audio": ("blob", FAKE_WEBM, "audio/webm")}

    assert client.post("/intake/transcribe", files=audio).status_code == 401
    admin = login(client, "test_admin")
    assert client.post("/intake/transcribe", headers=admin, files=audio).status_code == 403

    citizen = register_citizen(client, "voice_errors")
    bad = client.post("/intake/transcribe", headers=citizen, files={"audio": ("a.txt", b"hello", "text/plain")})
    assert bad.status_code == 422

    @contextmanager
    def no_key():
        raise LLMError("OPENAI_API_KEY is not configured")
        yield  # pragma: no cover

    monkeypatch.setattr("app.routers.intake.create_client", no_key)
    down = client.post("/intake/transcribe", headers=citizen, files=audio)
    assert down.status_code == 503 and "type" in down.json()["detail"]


# ------------------------------------------------------------------ language hint + read aloud

from app.ai.speech import synthesize  # noqa: E402
from app.ai.transcription import language_options  # noqa: E402


def test_language_hint_matches_the_model_family():
    assert language_options("gpt-transcribe", "mr") == {"languages": ["mr", "en"]}
    assert language_options("gpt-transcribe", "hi") == {"languages": ["hi", "en"]}
    assert language_options("gpt-transcribe", "en") == {"languages": ["en"]}
    assert language_options("whisper-1", "mr") == {"language": "mr"}
    assert language_options("gpt-transcribe", None) == {}
    assert language_options("gpt-transcribe", "fr") == {}


def test_transcribe_endpoint_passes_the_language_hint(test_env, monkeypatch):
    client, _ = test_env
    fake = fake_openai(text="बस स्थानकाजवळ पाईपलाईन फुटली आहे")
    use_openai(monkeypatch, fake)
    citizen = register_citizen(client, "voice_hint")
    response = client.post("/intake/transcribe", headers=citizen, data={"language": "mr"},
                           files={"audio": ("blob", FAKE_WEBM, "audio/webm")})
    assert response.status_code == 200, response.text
    assert fake.kwargs["languages"] == ["mr", "en"]
    bad = client.post("/intake/transcribe", headers=citizen, data={"language": "fr"},
                      files={"audio": ("blob", FAKE_WEBM, "audio/webm")})
    assert bad.status_code == 422


def fake_speech():
    client = Mock()

    def create(**kwargs):
        client.kwargs = kwargs
        return SimpleNamespace(read=lambda: b"ID3fake-mp3")

    client.audio.speech.create.side_effect = create
    return client


def test_synthesize_asks_for_the_language_and_limits_length():
    client = fake_speech()
    assert synthesize("यह किस तालुका में है?", language="hi", client=client, model="m", voice="coral") == b"ID3fake-mp3"
    assert "Hindi" in client.kwargs["instructions"] and client.kwargs["response_format"] == "mp3"
    with pytest.raises(ValueError):
        synthesize("x" * 601, language="hi", client=client, model="m", voice="coral")
    with pytest.raises(ValueError):
        synthesize("   ", language="hi", client=client, model="m", voice="coral")


def test_speak_endpoint(test_env, monkeypatch):
    client, _ = test_env
    use_openai(monkeypatch, fake_speech())
    citizen = register_citizen(client, "voice_speak")
    ok = client.post("/intake/speak", headers=citizen, json={"text": "ही समस्या किती तातडीची आहे?", "language": "mr"})
    assert ok.status_code == 200 and ok.headers["content-type"] == "audio/mpeg" and ok.content == b"ID3fake-mp3"
    assert client.post("/intake/speak", json={"text": "hi", "language": "mr"}).status_code == 401
    assert client.post("/intake/speak", headers=login(client, "test_admin"), json={"text": "hi"}).status_code == 403
    assert client.post("/intake/speak", headers=citizen, json={"text": "x" * 601}).status_code == 422

    @contextmanager
    def no_key():
        raise LLMError("OPENAI_API_KEY is not configured")
        yield  # pragma: no cover

    monkeypatch.setattr("app.routers.intake.create_client", no_key)
    assert client.post("/intake/speak", headers=citizen, json={"text": "hello"}).status_code == 503
