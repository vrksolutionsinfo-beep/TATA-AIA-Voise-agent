"""Installation only. Validate Git blob IDs and LFS SHA-256 before replacing a file."""

import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import urllib.request
from functools import partial
import time

ROOT = Path(__file__).resolve().parents[1] / "models"


def fetch_file(repo, revision, dest, entry):
    name = entry["rfilename"]
    target = dest / name
    target.parent.mkdir(parents=True, exist_ok=True)
    expected = entry.get("lfs", {}).get("sha256", entry["blobId"])

    def valid(path):
        if not path.exists():
            return False
        digest = (
            hashlib.sha256()
            if len(expected) == 64
            else hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
        )
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1048576), b""):
                digest.update(block)
        return digest.hexdigest() == expected

    if valid(target):
        return
    tmp = target.with_suffix(target.suffix + ".part")
    for attempt in range(3):
        try:
            urllib.request.urlretrieve(
                f"https://huggingface.co/{repo}/resolve/{revision}/{name}", tmp
            )
            if not valid(tmp):
                raise ValueError(f"Checksum mismatch: {name}")
            tmp.replace(target)
            return
        except Exception:
            tmp.unlink(missing_ok=True)
            if attempt == 2:
                raise
            time.sleep(1)


def download(name, repo, revision):
    url = f"https://huggingface.co/api/models/{repo}/revision/{revision}?blobs=true"
    with urllib.request.urlopen(url) as response:
        model = json.load(response)
    files = [
        f
        for f in model["siblings"]
        if f["rfilename"].startswith(("onnx/", "indic_tiny_tts/"))
        or f["rfilename"]
        in {
            "LICENSE.md",
            "README.md",
            "config.json",
            "model.bin",
            "tokenizer.json",
            "vocabulary.txt",
            "vocabulary.json",
            "preprocessor_config.json",
        }
    ]
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        list(pool.map(partial(fetch_file, repo, model["sha"], ROOT / name), files))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "model", choices=["indic", "base", "tiny", "vosk", "telugu-small"]
    )
    name = parser.parse_args().model
    if name == "vosk":
        import tempfile
        import zipfile

        ROOT.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "model.zip"
            urllib.request.urlretrieve(
                "https://alphacephei.com/vosk/models/vosk-model-small-te-0.42.zip",
                archive,
            )
            if (
                hashlib.sha256(archive.read_bytes()).hexdigest()
                != "3e77b05becc7599a596ccebd8b22cb95eb4eca0cfca524827cdfbfd66af09497"
            ):
                raise ValueError("Vosk archive checksum mismatch")
            with zipfile.ZipFile(archive) as bundle:
                bundle.extractall(ROOT)
    elif name == "telugu-small":
        download(
            name,
            "ukta-app/whisper-telugu-ct2",
            "bbe04dab5f753b0fb572b2ce783ea07d8fd93cb0",
        )
    elif name == "indic":
        download(
            name,
            "sulabhkatiyar/indic-tiny-tts-telugu",
            "fb552545f06d76d7b5d6365827b69c0bda465767",
        )
    else:
        download(
            name,
            f"Systran/faster-whisper-{name}",
            "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"
            if name == "base"
            else "d90ca5fe260221311c53c58e660288d3deb8d356",
        )
