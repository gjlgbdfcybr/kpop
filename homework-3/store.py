import base64
import binascii
import json
import os
import uuid
from pathlib import Path
from common import ApiError, identifier, serve, text

ROOT = Path(os.getenv("DATA_DIR", "data/store"))
ROOT.mkdir(parents=True, exist_ok=True)


def route(method, path, data):
    if method == "POST" and path == "/artifacts":
        filename = text(data, "filename")
        encoded = data.get("content_base64")
        if not isinstance(encoded, str):
            raise ApiError(400, "content_base64 must be a string")
        try:
            content = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            raise ApiError(400, "Invalid base64")
        if len(content) > 1000000:
            raise ApiError(413, "File exceeds 1 MB")
        artifact_id = uuid.uuid4().hex
        artifact = {"artifact_id": artifact_id, "filename": filename, "content_base64": encoded, "size": len(content)}
        temporary = ROOT / (artifact_id + ".tmp")
        temporary.write_text(json.dumps(artifact), encoding="utf-8")
        temporary.replace(ROOT / (artifact_id + ".json"))
        return 201, {"artifact_id": artifact_id, "filename": filename, "size": len(content)}
    if method == "GET" and path.startswith("/artifacts/"):
        artifact_id = identifier(path.removeprefix("/artifacts/"))
        file = ROOT / (artifact_id + ".json")
        if not file.exists():
            raise ApiError(404, "Artifact not found")
        return 200, json.loads(file.read_text(encoding="utf-8"))
    raise ApiError(404, "Route not found")


if __name__ == "__main__":
    serve(route)
