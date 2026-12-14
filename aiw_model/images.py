"""Validate and project explicitly selected images. No file access."""
import base64
import hashlib

MAX_BYTES = 512 * 1024
MIMES = {"image/png", "image/jpeg", "image/gif", "image/webp"}


def validate(images):
    if not isinstance(images, (list, tuple)) or len(images) > 4:
        raise RuntimeError("MODEL_IMAGES_LIMIT")
    result, total, seen = [], 0, set()
    for image in images:
        if not isinstance(image, dict) or set(image) != {"id", "mime", "sha256", "base64"}:
            raise RuntimeError("MODEL_IMAGE_INVALID")
        if not isinstance(image["id"], str) or not 1 <= len(image["id"]) <= 128 or image["id"] in seen or image["mime"] not in MIMES:
            raise RuntimeError("MODEL_IMAGE_INVALID")
        seen.add(image["id"])
        if not isinstance(image["base64"], str) or len(image["base64"]) > (MAX_BYTES + 2) // 3 * 4:
            raise RuntimeError("MODEL_IMAGES_LIMIT")
        try:
            raw = base64.b64decode(image["base64"], validate=True)
        except (ValueError, TypeError) as error:
            raise RuntimeError("MODEL_IMAGE_INVALID") from error
        total += len(raw)
        if not raw or total > MAX_BYTES or hashlib.sha256(raw).hexdigest() != image["sha256"]:
            raise RuntimeError("MODEL_IMAGE_INVALID_OR_CHANGED")
        result.append({**image, "data": raw, "url": "data:" + image["mime"] + ";base64," + image["base64"]})
    return result


def input_message(images, text):
    selected = validate(images)
    return [{"role": "user", "content": [{"type": "input_text", "text": text},
        *[{"type": "input_image", "image_url": image["url"], "detail": "auto"} for image in selected]]}]


def codex_input(images, text):
    return [{"type": "text", "text": text},
            *[{"type": "image", "url": image["url"]} for image in validate(images)]]


def observed(items):
    if isinstance(items, list):
        return [observed(item) for item in items]
    if not isinstance(items, dict):
        return items
    if items.get("type") in {"input_image", "image"}:
        url = items.get("image_url") or items.get("url", "")
        if isinstance(url, str) and url.startswith("data:image/") and ";base64," in url:
            header, encoded = url.split(";base64,", 1)
            raw = base64.b64decode(encoded, validate=True)
            return {"type": "image_reference", "mime": header[5:], "sha256": hashlib.sha256(raw).hexdigest(),
                    "bytes": len(raw), "representation": "HASHED_REFERENCE"}
    return {key: observed(value) for key, value in items.items()}
