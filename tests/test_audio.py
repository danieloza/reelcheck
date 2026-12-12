import io
import socket
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from server import audio


def wav(duration=1, silent=False):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8000)
        file.writeframes((b"\x00\x00" if silent else b"\x00\x20") * 8000 * duration)
    return buffer.getvalue()


def test_missing_model_never_triggers_download(monkeypatch, tmp_path):
    monkeypatch.setattr(audio, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(audio, "_load", lambda: pytest.fail("unavailable"))
    assert not audio.ready()
    with pytest.raises(RuntimeError, match="prepare_audio"):
        audio.transcribe(wav())


def test_language_and_size(monkeypatch):
    monkeypatch.setattr(audio, "MAX_BYTES", 30)
    with pytest.raises(ValueError, match="32 MB"):
        audio.transcribe(wav())
    with pytest.raises(ValueError, match="język"):
        audio.transcribe(wav(), "bad")


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "Brak nagrania"),
        (b"#EXTM3U\nhttps://example.invalid/track.wav", "Wybierz"),
        (b"\x1aE\xdf\xa3broken", "odczytać"),
        (wav(silent=True), "Brak dźwięku"),
        (wav(duration=181), "3 minuty"),
    ],
)
def test_unusable_audio_does_not_run_whisper(monkeypatch, data, message):
    monkeypatch.setattr(audio, "ready", lambda: True)
    monkeypatch.setattr(audio, "_load", lambda: pytest.fail("invalid audio"))
    with pytest.raises(ValueError, match=message):
        audio.transcribe(data)


def test_segments_and_autodetection(monkeypatch):
    def fake_transcribe(samples, **options):
        assert samples.shape == (16000,)
        assert options["language"] is None
        segments = [
            SimpleNamespace(start=0, end=0.25, text=" Tekst"),
            SimpleNamespace(start=0.25, end=0.5, text=" "),
            SimpleNamespace(start=0.5, end=1.1, text="rolki."),
        ]
        return iter(segments), SimpleNamespace(language="pl")

    monkeypatch.setattr(audio, "ready", lambda: True)
    monkeypatch.setattr(audio, "_model", SimpleNamespace(transcribe=fake_transcribe))
    assert audio.transcribe(wav(), "auto") == {
        "language": "pl",
        "duration": 1.0,
        "text": "Tekst rolki.",
        "segments": [
            {"start": 0.0, "end": 0.25, "text": "Tekst"},
            {"start": 0.5, "end": 1.0, "text": "rolki."},
        ],
    }


def test_bounded_concurrency(monkeypatch):
    monkeypatch.setattr(audio, "ready", lambda: True)
    with audio._lock, pytest.raises(RuntimeError, match="Trwa inna transkrypcja"):
        audio.transcribe(wav())


def test_speech_detection_and_inference_error(monkeypatch):
    monkeypatch.setattr(audio, "ready", lambda: True)
    monkeypatch.setattr(
        audio, "_model", SimpleNamespace(transcribe=lambda *a, **k: ([], None))
    )
    with pytest.raises(ValueError, match="Nie wykryto mowy"):
        audio.transcribe(wav())

    def broken(*args, **kwargs):
        raise RuntimeError("private path")

    monkeypatch.setattr(audio, "_model", SimpleNamespace(transcribe=broken))
    with pytest.raises(RuntimeError, match="Whisper") as exc:
        audio.transcribe(wav())
    assert "private" not in str(exc.value)
    assert not audio._lock.locked()

    def oom(*args, **kwargs):
        raise RuntimeError("mkl_malloc: failed to allocate memory")

    monkeypatch.setattr(audio, "_model", SimpleNamespace(transcribe=oom))
    with pytest.raises(RuntimeError, match="pamięci"):
        audio.transcribe(wav())


def test_optional_real_polish_webm_offline(monkeypatch):
    sample = Path(__file__).resolve().parents[1] / "extension/sample.webm"
    if not sample.exists() or not audio.ready():
        pytest.skip("Optional local Polish sample and model are required")

    def block(*args):
        pytest.fail("No network calls expected during local recognition")

    monkeypatch.setattr(socket.socket, "connect", block)
    monkeypatch.setattr(socket, "getaddrinfo", block)
    result = audio.transcribe(sample.read_bytes())
    assert result["language"] == "pl"
    assert "inflac" in result["text"].lower()
    assert result["segments"] and result["duration"] > 1
