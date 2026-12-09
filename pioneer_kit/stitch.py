"""Register a flat-floor mosaic to the first, central frame."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def corners(image):
    height, width = image.shape[:2]
    return np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]])


def project_outline(image, matrix):
    outline = cv2.perspectiveTransform(corners(image)[None], matrix)[0]
    if not np.isfinite(outline).all() or not cv2.isContourConvex(outline):
        raise ValueError("Invalid projected frame")
    height, width = image.shape[:2]
    area = cv2.contourArea(outline, oriented=True) / (width * height)
    if not 0.4 <= area <= 2.5 or np.abs(outline).max() > 5 * max(height, width):
        raise ValueError("Implausible projected frame")
    return outline


def frame_match(source, reference, matcher):
    key_a, desc_a = source
    key_b, desc_b = reference
    if desc_a is None or desc_b is None or len(desc_a) < 2 or len(desc_b) < 2:
        return None
    good = [pair[0] for pair in matcher.knnMatch(desc_a, desc_b, k=2)
            if len(pair) == 2 and pair[0].distance < 0.73 * pair[1].distance]
    if len(good) < 16:
        return None
    a = np.float32([key_a[m.queryIdx].pt for m in good])
    b = np.float32([key_b[m.trainIdx].pt for m in good])
    matrix, mask = cv2.findHomography(a, b, cv2.RANSAC, 3.0)
    if matrix is None or mask is None:
        return None
    keep = mask.ravel().astype(bool)
    count = int(keep.sum())
    if count < 14 or count < 0.45 * len(good):
        return None
    if min(cv2.contourArea(cv2.convexHull(points[keep])) for points in (a, b)) < 1000:
        return None
    error = np.linalg.norm(cv2.perspectiveTransform(a[keep][None], matrix)[0] - b[keep], axis=1)
    if float(np.median(error)) > 2.0:
        return None
    return matrix


def align(images):
    detector = cv2.SIFT_create(nfeatures=1800)
    features = [detector.detectAndCompute(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), None)
                for image in images]
    matcher = cv2.BFMatcher(cv2.NORM_L2)
    transforms = {0: np.eye(3)}
    pending = set(range(1, len(images)))
    for reference in range(len(images)):
        # In a five-point plan each corner should match the center directly.
        candidates = pending.copy()
        references = (0,) if reference == 0 else tuple(idx for idx in transforms if idx != 0)
        if not candidates or not references:
            break
        for index in sorted(candidates):
            for anchor in references:
                matrix = frame_match(features[index], features[anchor], matcher)
                if matrix is None:
                    continue
                candidate = transforms[anchor] @ matrix
                try:
                    project_outline(images[index], candidate)
                except ValueError:
                    continue
                transforms[index] = candidate
                pending.remove(index)
                break
        if pending == candidates:
            break
    if pending:
        frames = ", ".join(str(i + 1) for i in sorted(pending))
        raise ValueError(f"Could not align frames {frames}. Keep the original JPEGs.")
    return [transforms[i] for i in range(len(images))]


def mosaic(images, info=None):
    """Return the blended mosaic. If info is a dict, it receives the pixel offset of
    frame 0 inside the mosaic (mosaic = frame-0 pixel plane shifted by offset_px)."""
    height0, width0 = images[0].shape[:2]
    if info is not None:
        info.update({"reference_frame": 0, "frame_size_px": [width0, height0],
                     "offset_px": [0, 0], "frames": len(images)})
    if len(images) == 1:
        return images[0]
    transforms = align(images)
    outline = np.concatenate([project_outline(image, transform)
                              for image, transform in zip(images, transforms)])
    lo = np.floor(outline.min(axis=0)).astype(int)
    hi = np.ceil(outline.max(axis=0)).astype(int)
    width, height = (int(value) for value in hi - lo + 1)
    if width * height > 12_000_000:
        raise ValueError("Projected mosaic is too large")
    offset = np.float64([[1, 0, -lo[0]], [0, 1, -lo[1]], [0, 0, 1]])
    if info is not None:
        info["offset_px"] = [int(-lo[0]), int(-lo[1])]
        info["mosaic_size_px"] = [width, height]
    total = np.zeros((height, width, 3), dtype=np.float32)
    weights = np.zeros((height, width), dtype=np.float32)
    for image, matrix in zip(images, transforms):
        mask = np.pad(np.ones(image.shape[:2], np.uint8), 1)
        feather = cv2.distanceTransform(mask, cv2.DIST_L2, 3)[1:-1, 1:-1]
        feather = np.clip(feather / 36, 0.01, 1)
        transform = offset @ matrix
        total += cv2.warpPerspective(image.astype(np.float32) * feather[..., None],
                                     transform, (width, height))
        weights += cv2.warpPerspective(feather, transform, (width, height))
    return np.clip(total / np.maximum(weights[..., None], 1e-6), 0, 255).astype(np.uint8)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    manifest = json.loads((args.run / "run.json").read_text(encoding="utf-8"))
    ready = manifest.get("capture_complete", manifest["finished"] and manifest["stage"] == "complete")
    if manifest["mode"] != "survey" or not ready or not manifest["frames"]:
        raise SystemExit("Survey captures are not complete")
    paths = [args.run / frame["file"] for frame in manifest["frames"]]
    try:
        images = [cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR) for path in paths]
        if any(image is None for image in images):
            raise ValueError("A captured JPEG could not be decoded")
        info = {}
        ok, encoded = cv2.imencode(".jpg", mosaic(images, info), [cv2.IMWRITE_JPEG_QUALITY, 95])
        if not ok:
            raise ValueError("Could not encode the mosaic")
        result = args.run / "mosaic.jpg"
        partial = result.with_suffix(".tmp")
        partial.write_bytes(encoded.tobytes())
        partial.replace(result)
        # Geometry sidecar for ground_station/vision/detect_mosaic.py (pixel -> room metres).
        info["reference_target_room_m"] = manifest["frames"][0].get("target_room_m")
        (args.run / "mosaic.json").write_text(json.dumps(info), encoding="utf-8")
    except (ValueError, OSError, cv2.error) as exc:
        raise SystemExit(f"Mosaic failed: {exc}") from exc
    print(result, flush=True)


if __name__ == "__main__":
    main()

