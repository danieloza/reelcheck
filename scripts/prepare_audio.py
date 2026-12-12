"""Fetch the pinned Whisper model once. The server never calls this script."""

import hashlib
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.audio import MODEL_DIR, MODEL_FILES

REVISION = "536b0662742c02347bc0e980a01041f333bce120"
BASE_URL = f"https://huggingface.co/Systran/faster-whisper-small/resolve/{REVISION}"
SHA256 = {
    "config.json": "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
    "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
}


def prepare() -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name, size in MODEL_FILES.items():
        target = MODEL_DIR / name
        if target.is_file() and target.stat().st_size == size:
            with target.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() == SHA256[name]:
                    continue
        print(f"Pobieranie {name} ({size / 1e6:.1f} MB)...", flush=True)
        digest = hashlib.sha256()
        with tempfile.TemporaryDirectory(dir=MODEL_DIR) as tmp:
            staging = Path(tmp) / name
            with (
                urlopen(f"{BASE_URL}/{name}?download=true", timeout=120) as response,
                staging.open("wb") as out,
            ):
                while chunk := response.read(1024 * 1024):
                    out.write(chunk)
                    digest.update(chunk)
                    if out.tell() > size:
                        raise ValueError(f"Niewłaściwy rozmiar pliku {name}.")
            if digest.hexdigest() != SHA256[name]:
                raise ValueError(f"Niezgodna suma kontrolna {name}.")
            staging.replace(target)
    print("Whisper small jest gotowy do pracy offline.")


if __name__ == "__main__":
    try:
        prepare()
    except (OSError, ValueError) as error:
        sys.exit(f"Nie udało się przygotować modelu. {error}")
