"""Selected frozen images, optional request-owned Files, and metadata-only observation."""
from __future__ import annotations

import inspect
import os
import time

from aiw_model.images import codex_input, input_message, observed, validate


def wrap(model, client, request, config):
    images = validate(request.model_images)
    transport = os.environ.get("AIW_MODEL_IMAGE_TRANSPORT", "inline")
    if transport not in {"inline", "files"}:
        raise RuntimeError("MODEL_IMAGE_TRANSPORT_INVALID")
    if not images or transport == "inline":
        return model
    if config.provider == "openai" and config.protocol != "responses":
        raise RuntimeError("MODEL_FILES_PROTOCOL_UNSUPPORTED")
    parameters = inspect.signature(client.files.create).parameters
    if "expires_after" not in parameters:
        raise RuntimeError("MODEL_FILES_SDK_EXPIRY_UNSUPPORTED")
    from agents.models.interface import Model
    selected = {image["url"]: image for image in images}
    owned = {}

    def event(status, **facts):
        request.attempt.evidence.record("model-file", status=status, provider=config.provider, **facts)

    async def project(value):
        if isinstance(value, list):
            return [await project(item) for item in value]
        if not isinstance(value, dict):
            return value
        image = selected.get(value.get("image_url")) if value.get("type") == "input_image" else None
        if image is not None:
            request.attempt.check()
            sha = image["sha256"]
            if sha not in owned:
                event("upload-started", sourceHash=sha)
                try:
                    suffix = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}[image["mime"]]
                    result = await client.files.create(file=(sha + "." + suffix, image["data"], image["mime"]), purpose="user_data",
                                                       expires_after={"anchor": "created_at", "seconds": 3600})
                    identity, expiry = result.id, getattr(result, "expires_at", None)
                    if not isinstance(identity, str) or not identity.startswith("file-") or len(identity) > 256:
                        raise RuntimeError("MODEL_FILE_RESPONSE_INVALID")
                    owned[sha] = (identity, expiry)
                    event("created", sourceHash=sha, fileId=identity)
                    if type(expiry) is not int or not time.time() < expiry <= time.time() + 3900:
                        raise RuntimeError("MODEL_FILE_EXPIRY_UNCONFIRMED")
                    event("uploaded", sourceHash=sha, fileId=identity, expiresAt=expiry)
                except BaseException:
                    request.attempt.resource_uncertain = True
                    event("upload-outcome-unknown", sourceHash=sha)
                    raise
            identity, expiry = owned[sha]
            if expiry <= time.time():
                raise RuntimeError("MODEL_FILE_EXPIRED")
            return {"type": "input_image", "file_id": identity, "detail": value.get("detail", "auto")}
        return {key: await project(item) for key, item in value.items()}

    class ImagesModel(Model):
        @property
        def last_usage(self):
            return getattr(model, "last_usage", None)

        async def get_response(self, system_instructions, input, *args, **kwargs):
            return await model.get_response(system_instructions, await project(input), *args, **kwargs)

        def stream_response(self, system_instructions, input, *args, **kwargs):
            async def stream():
                projected = await project(input)
                async for item in model.stream_response(system_instructions, projected, *args, **kwargs):
                    yield item
            return stream()

        async def close(self):
            try:
                for identity, expiry in owned.values():
                    try:
                        result = await client.files.delete(identity, timeout=5)
                        if result.deleted is not True or result.id != identity:
                            raise RuntimeError("MODEL_FILE_DELETE_UNCONFIRMED")
                        event("deleted", fileId=identity)
                    except Exception:
                        # Only IDs created by this request are touched. TTL is the crash/cleanup backstop.
                        event("cleanup-unconfirmed", fileId=identity, expiresAt=expiry)
            finally:
                close = getattr(model, "close", None)
                if close:
                    await close()

    return ImagesModel()
