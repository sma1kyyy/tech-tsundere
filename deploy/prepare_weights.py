"""Prepare the field laptop once, while an Internet connection is available."""
import argparse
import hashlib
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen

CHECKSUMS = {
    "n": "9b09cc8bf347f0fc8a5f7657480587f25db09b34bf33b0652110fb03a8ad4fef",
    "x": "9fdd44a31c504547ffb81d2c6d9e6dac3493c8eaa8b0398d3f43bae6c7003e92",
}


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description="Скачать проверенные веса Ultralytics для офлайн-вылета")
    parser.add_argument("--size", choices=CHECKSUMS, default="n")
    args = parser.parse_args()
    name = f"yolo26{args.size}.pt"
    target = Path(__file__).resolve().parents[1] / name
    expected = CHECKSUMS[args.size]
    if target.exists():
        if checksum(target) != expected:
            raise SystemExit(f"Существующий {target} отличается от эталона. Переместите его перед загрузкой.")
    else:
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            dest = Path(tmp) / name
            url = f"https://github.com/ultralytics/assets/releases/download/v8.4.0/{name}"
            with urlopen(url, timeout=60) as response, dest.open("wb") as out:
                shutil.copyfileobj(response, out)
            if checksum(dest) != expected:
                raise SystemExit("Контрольная сумма загруженного файла не совпала")
            dest.replace(target)
    print(f"Готово: {target}")


if __name__ == "__main__":
    main()
