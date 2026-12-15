import io
import os
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from integrations.speech import MODEL, RATE, create_speech_router
from shared import config


def wav(samples=b"\x80\x00" * (RATE // 3)):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as stream:
        stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        stream.writeframes(samples)
    return buffer.getvalue()


@pytest.fixture
def speech(monkeypatch):
    monkeypatch.setenv("DWARAPALA_GRANITE_SPEECH_CLI", "granite-speech.exe")
    monkeypatch.setattr("integrations.speech.shutil.which", lambda command: command)
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "a-credential-outside-the-speech-runtime")
    app = FastAPI()
    from fastapi import HTTPException

    def pin_check(pin):
        if pin != "1234":
            raise HTTPException(401, "Invalid demo PIN")

    app.include_router(create_speech_router(pin_check))
    return TestClient(app)


def transcription(client, raw, language="en"):
    return client.post("/speech/transcribe", params={"language": language},
                       headers={"X-Demo-Pin": "1234"}, content=raw)


def test_english_transcript_uses_granite_model_and_removes_audio(speech, monkeypatch):
    paths = []

    def run(args, **kwargs):
        assert args[args.index("--model") + 1] == MODEL
        assert args[args.index("--language") + 1] == "en"
        assert "RAZORPAY_KEY_SECRET" not in kwargs["env"]
        input_path = Path(args[1])
        paths.append(input_path)
        assert input_path.read_bytes() == wav()
        input_path.with_suffix(".txt").write_text("Buy headphones under 3000\n", encoding="utf-8")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("integrations.speech.subprocess.run", run)
    response = transcription(speech, wav())
    assert response.json() == {"text": "Buy headphones under 3000", "model": MODEL, "language": "en"}
    assert not paths[0].exists()


def test_pin_empty_audio_and_unsupported_kannada(speech):
    assert speech.post("/speech/transcribe", content=wav()).status_code == 401
    assert transcription(speech, b"").status_code == 422
    assert transcription(speech, wav(b"\x00" * RATE)).status_code == 422
    assert transcription(speech, wav(), language="kn").status_code == 422
    assert "kn" not in speech.get("/speech").json()["languages"]


def test_unavailable_runtime_and_recognition_failure(speech, monkeypatch):
    monkeypatch.setattr("integrations.speech.shutil.which", lambda command: None)
    assert transcription(speech, wav()).status_code == 503
    monkeypatch.setattr("integrations.speech.shutil.which", lambda command: command)
    monkeypatch.setattr("integrations.speech.subprocess.run", lambda *args, **kwargs: SimpleNamespace(returncode=1))
    assert transcription(speech, wav()).status_code == 502


def test_project_env_is_rooted_and_process_precedence_wins(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("DW_TEST_ONE=root\nDW_TEST_TWO=ignored\nDW_TEST_BLANK=\n", encoding="utf-8")
    elsewhere = tmp_path / "shell"
    elsewhere.mkdir()
    (elsewhere / ".env").write_text("DW_TEST_ONE=wrong\n", encoding="utf-8")
    monkeypatch.chdir(elsewhere)
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    for name in ("DW_TEST_ONE", "DW_TEST_BLANK"):
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    monkeypatch.setenv("DW_TEST_TWO", "process")
    config.load_project_env()
    assert os.environ["DW_TEST_ONE"] == "root"
    assert os.environ["DW_TEST_TWO"] == "process"
    assert "DW_TEST_BLANK" not in os.environ
