"""Local, bounded media decoding and CPU transcription. No download on requests."""

import os
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
from threading import Lock

MODEL_DIR = Path(__file__).resolve().parents[1] / ".models" / "faster-whisper-small"
MODEL_FILES = {
    "config.json": 2370,
    "tokenizer.json": 2203239,
    "vocabulary.txt": 459861,
    "model.bin": 483546902,
}
MAX_SECONDS = 180
MAX_BYTES = 32 * 1024 * 1024
SAMPLE_RATE = 16_000
_lock = Lock()
_model = None


class _MediaError(ValueError):
    """Only these decoder messages are safe to display to users."""


def ready() -> bool:
    """Cheap capability check. Checksums are verified once in prepare_audio.py."""
    try:
        return all(find_spec(pkg) for pkg in ("av", "numpy", "faster_whisper")) and all(
            (MODEL_DIR / name).stat().st_size == size
            for name, size in MODEL_FILES.items()
        )
    except OSError:
        return False


def _format(data: bytes) -> str:
    # Explicit demuxers keep playlists and other indirect input formats out.
    if data.startswith(b"\x1aE\xdf\xa3"):
        return "matroska"
    if data[4:8] in (b"ftyp", b"moov", b"mdat"):
        return "mov"
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return "wav"
    if data.startswith(b"OggS"):
        return "ogg"
    if data.startswith(b"fLaC"):
        return "flac"
    if data.startswith((b"\xff\xf1", b"\xff\xf9")):
        return "aac"
    if data.startswith(b"ID3") or (len(data) > 1 and data[0] == 255 and data[1] >= 224):
        return "mp3"
    raise ValueError("Wybierz nagranie WebM, MP4, M4A, WAV, MP3, AAC, Ogg lub FLAC.")


def _decode(data: bytes):
    import av
    import numpy as np

    media_format = _format(data)
    pcm = bytearray()
    converter = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)

    def convert(frame):
        for sample in converter.resample(frame):
            if len(pcm) + sample.samples * 2 > MAX_SECONDS * SAMPLE_RATE * 2:
                raise _MediaError(
                    "Nagranie przekracza 3 minuty. Wybierz krótszy fragment."
                )
            pcm.extend(sample.to_ndarray().tobytes())

    # Feed only the supplied bytes. Forbid resolving external references in media.
    try:
        with av.open(
            BytesIO(data), format=media_format, options={"protocol_whitelist": ""}
        ) as container:
            if not container.streams.audio:
                raise _MediaError("Nagranie nie zawiera ścieżki audio.")
            for frame in container.decode(audio=0):
                frame.pts = None
                convert(frame)
            convert(None)
    except _MediaError:
        raise
    except (
        av.error.FFmpegError,
        OSError,
        EOFError,
        ValueError,
        OverflowError,
        RuntimeError,
    ) as error:
        raise ValueError("Nie udało się odczytać ścieżki audio.") from error
    audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
    if not audio.size or not np.any(audio):
        raise ValueError("Brak dźwięku. Włącz dźwięk rolki i spróbuj ponownie.")
    return audio


def _load():
    global _model
    if _model is None:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        import onnxruntime
        from faster_whisper import WhisperModel

        onnxruntime.disable_telemetry_events()
        _model = WhisperModel(
            str(MODEL_DIR),
            device="cpu",
            compute_type="int8",
            local_files_only=True,
            cpu_threads=min(os.cpu_count() or 2, 4),
        )
    return _model


def transcribe(data: bytes, language: str = "pl") -> dict:
    if language not in ("pl", "en", "auto"):
        raise ValueError("Wybierz język polski, angielski lub automatyczne wykrywanie.")
    if not data:
        raise ValueError("Brak nagrania.")
    if len(data) > MAX_BYTES:
        raise ValueError("Nagranie przekracza 32 MB.")
    if not ready():
        raise RuntimeError(
            "Brakuje lokalnego modelu. Uruchom scripts/prepare_audio.py."
        )
    if not _lock.acquire(blocking=False):
        raise RuntimeError("Trwa inna transkrypcja. Spróbuj za chwilę.")
    try:
        try:
            audio = _decode(data)
        except (ImportError, OSError) as error:
            raise RuntimeError("Brakuje bibliotek do odczytu nagrań.") from error
        duration = round(len(audio) / SAMPLE_RATE, 3)
        try:
            stream, info = _load().transcribe(
                audio,
                language=None if language == "auto" else language,
                beam_size=3,
                temperature=0.0,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
                condition_on_previous_text=False,
            )
            segments = []
            for s in stream:
                start = max(0.0, round(s.start, 3))
                end = min(duration, round(s.end, 3))
                if s.text.strip() and end > start:
                    segments.append(
                        {"start": start, "end": end, "text": s.text.strip()}
                    )
        except Exception as error:
            if (
                isinstance(error, MemoryError)
                or "allocate memory" in str(error).lower()
            ):
                raise RuntimeError(
                    "Za mało wolnej pamięci dla Whisper. Zamknij zbędne programy i spróbuj ponownie."
                ) from error
            raise RuntimeError(
                "Nie udało się uruchomić transkrypcji Whisper."
            ) from error
    finally:
        _lock.release()
    if not segments:
        raise ValueError("Nie wykryto mowy. Spróbuj nagrać wyraźniejszy fragment.")
    return {
        "text": " ".join(s["text"] for s in segments),
        "segments": segments,
        "language": info.language,
        "duration": duration,
    }
