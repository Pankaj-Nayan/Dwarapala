"""Bounded local Granite Speech adapter. Audio and transcripts are temporary."""

import io
import os
import shutil
import subprocess
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

MODEL = "granite-speech-4.1-2b-plus"
MAX_SECONDS = 15
RATE = 16_000
MAX_BYTES = MAX_SECONDS * RATE * 2 + 1024
SUPPORTED_LANGUAGES = ("en", "fr", "de", "es", "pt")


class GraniteSpeech:
    def __init__(self):
        self.cli = os.environ.get("DWARAPALA_GRANITE_SPEECH_CLI", "").strip()
        self.slot = BoundedSemaphore(1)

    def availability(self) -> dict:
        return {"model": MODEL, "languages": list(SUPPORTED_LANGUAGES),
                "configured": bool(self.cli and shutil.which(self.cli) and shutil.which("llama-cli"))}

    def transcribe(self, audio: bytes, language: str) -> str:
        if language not in SUPPORTED_LANGUAGES:
            raise HTTPException(422, "Granite Speech does not support this language")
        try:
            with wave.open(io.BytesIO(audio), "rb") as wav:
                if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, RATE):
                    raise HTTPException(422, "Expected 16 kHz mono PCM WAV audio")
                frames = wav.getnframes()
                if frames < RATE // 5 or frames > RATE * MAX_SECONDS:
                    raise HTTPException(422, "Record between 0.2 and 15 seconds")
                samples = wav.readframes(frames)
        except (wave.Error, EOFError) as exc:
            raise HTTPException(422, "Invalid or empty WAV recording") from exc
        if len(samples) != frames * 2 or not any(samples):
            raise HTTPException(422, "No audio captured")
        if not self.availability()["configured"]:
            raise HTTPException(503, "Granite Speech model or runtime unavailable")
        if not self.slot.acquire(blocking=False):
            raise HTTPException(429, "Granite Speech is busy. Try again shortly.")
        try:
            with TemporaryDirectory(prefix="dwarapala-speech-") as folder:
                audio_path = Path(folder) / "order.wav"
                audio_path.write_bytes(audio)
                output = Path(folder) / "order.txt"
                runtime_env = {key: value for key, value in os.environ.items() if key.upper() in {
                    "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "HOME", "LOCALAPPDATA",
                    "APPDATA", "HF_HOME", "HF_HUB_CACHE", "GRANITE_SPEECH_CACHE", "CUDA_PATH",
                }}
                result = subprocess.run(
                    [self.cli, str(audio_path), "--model", MODEL, "--language", language,
                     "--llama_cpp_quant", "Q4_K_M", "--output_format", "txt", "--output_dir", folder],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    env={**runtime_env, "HF_HUB_OFFLINE": "1"}, timeout=120, check=False,
                )
                if result.returncode == 2 and not output.is_file():
                    raise HTTPException(503, "Granite Speech model unavailable. Check the local weights and runtime.")
                if result.returncode or not output.is_file():
                    raise HTTPException(502, "Granite Speech recognition failed")
                text = " ".join(output.read_text(encoding="utf-8").split())
                if not text or len(text) > 300:
                    raise HTTPException(422, "No usable transcription. Try a short purchase instruction.")
                return text
        except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
            raise HTTPException(502, "Granite Speech recognition failed") from exc
        finally:
            self.slot.release()


def create_speech_router(require_pin) -> APIRouter:
    router = APIRouter()
    engine = GraniteSpeech()

    @router.get("/speech")
    def speech_status():
        return engine.availability()

    @router.post("/speech/transcribe")
    async def transcribe(request: Request, language: str = "en"):
        require_pin(request.headers.get("X-Demo-Pin"))
        recording = bytearray()
        async for chunk in request.stream():
            recording.extend(chunk)
            if len(recording) > MAX_BYTES:
                raise HTTPException(413, "Recording exceeds 15 seconds")
        text = await run_in_threadpool(engine.transcribe, bytes(recording), language)
        return {"text": text, "model": MODEL, "language": language}

    return router
