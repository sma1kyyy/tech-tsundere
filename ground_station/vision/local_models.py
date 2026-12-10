"""Model discovery and inference on a ground station without Internet access."""
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[2]

# COCO describes objects, not whether they have been discarded. Limit the default
# map to packaging candidates. Custom litter checkpoints keep their own taxonomy.
COCO_PACKAGING = frozenset({"bottle", "cup"})
MISSING_MODEL = "Нет локальных весов YOLO. Скопируйте best.pt в папку проекта или запустите python3 deploy/prepare_weights.py до выезда."


def is_coco(names):
    return len(names) == 80 and names.get(0) == "person" and names.get(39) == "bottle"


def is_model(path):
    if path.is_file():
        return path.suffix.lower() == ".pt"
    return path.is_dir() and path.name.endswith("_openvino_model") and any(
        p.with_suffix(".bin").is_file() for p in path.glob("*.xml")
    )


def available_models(root=ROOT):
    candidates = sorted(p.name for p in root.iterdir() if is_model(p) and p.resolve().parent == root.resolve())
    priority = ("best.pt", "yolo26n.pt", "yolo26x.pt")
    return [p for p in priority if p in candidates] + [p for p in candidates if p not in priority]


def resolve_model(path, root=ROOT):
    path = Path(path).expanduser()
    if not path.is_absolute() and path.parent == Path("."):
        path = root / path
    if not is_model(path):
        raise FileNotFoundError(MISSING_MODEL)
    return path.resolve()


def load_model(path):
    local = resolve_model(path)
    # Set before the first Ultralytics import: it caches its connectivity check
    # and otherwise tries to install optional packages at inference time.
    os.environ["YOLO_OFFLINE"] = "true"
    os.environ["YOLO_AUTOINSTALL"] = "false"
    os.environ["YOLO_SENTRY_DSN"] = ""
    from ultralytics import YOLO

    return YOLO(str(local), task="detect")
