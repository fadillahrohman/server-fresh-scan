import json
import os
import tempfile
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from flask import current_app


MODEL_ARTIFACTS = (
    "svm_fruit.joblib",
    "svm_freshness.joblib",
    "rf_freshness.joblib",
    "similarity_check.joblib",
    "spot_map.npz",
    "model_info.json",
)


class StorageError(RuntimeError):
    pass


def _object_key(key):
    parts = key.split("/")
    if not key or any(part in ("", ".", "..") for part in parts):
        raise ValueError("Invalid storage object path.")
    return quote(key, safe="/")


def _local_path(key):
    folder = current_app.config["UPLOAD_FOLDER"]
    if key.startswith("images/"):
        key = key.removeprefix("images/")
    return os.path.join(folder, *key.split("/"))


def _request(method, path, body=None, content_type=None, upsert=False):
    base_url = current_app.config["SUPABASE_URL"].rstrip("/")
    service_key = current_app.config["SUPABASE_SERVICE_ROLE_KEY"]
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
    }
    if body is not None:
        headers["Content-Type"] = content_type or "application/json"
    if upsert:
        headers["x-upsert"] = "true"

    request = Request(
        f"{base_url}/storage/v1/{path}",
        data=body,
        headers=headers,
        method=method,
    )
    try:
        with urlopen(request, timeout=30) as response:
            return response.read()
    except HTTPError as error:
        if error.code == 404:
            raise FileNotFoundError(path) from error
        raise StorageError(
            f"Supabase Storage returned HTTP {error.code} for {method}."
        ) from error


def put_object(key, data, content_type="application/octet-stream"):
    if current_app.config["STORAGE_BACKEND"] == "local":
        path = _local_path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as file:
            file.write(data)
        return

    bucket = quote(current_app.config["SUPABASE_STORAGE_BUCKET"], safe="")
    object_key = _object_key(key)
    _request(
        "POST",
        f"object/{bucket}/{object_key}",
        body=data,
        content_type=content_type,
        upsert=True,
    )


def get_object(key):
    if current_app.config["STORAGE_BACKEND"] == "local":
        with open(_local_path(key), "rb") as file:
            return file.read()

    bucket = quote(current_app.config["SUPABASE_STORAGE_BUCKET"], safe="")
    return _request("GET", f"object/{bucket}/{_object_key(key)}")


def delete_object(key):
    _object_key(key)
    if current_app.config["STORAGE_BACKEND"] == "local":
        try:
            os.remove(_local_path(key))
        except FileNotFoundError:
            pass
        return

    bucket = quote(current_app.config["SUPABASE_STORAGE_BUCKET"], safe="")
    body = json.dumps({"prefixes": [key]}).encode("utf-8")
    try:
        _request("DELETE", f"object/{bucket}", body=body)
    except FileNotFoundError:
        pass


def list_objects(prefix):
    if current_app.config["STORAGE_BACKEND"] == "local":
        folder = current_app.config["UPLOAD_FOLDER"]
        keys = []
        for root, _, names in os.walk(folder):
            for name in names:
                path = os.path.join(root, name)
                relative = os.path.relpath(path, folder).replace(os.sep, "/")
                if relative.startswith(prefix):
                    keys.append(relative)
        return keys

    bucket = quote(current_app.config["SUPABASE_STORAGE_BUCKET"], safe="")
    keys = []
    offset = 0
    while True:
        body = json.dumps(
            {
                "prefix": prefix.rstrip("/"),
                "limit": 1000,
                "offset": offset,
                "sortBy": {"column": "name", "order": "asc"},
            }
        ).encode("utf-8")
        response = _request("POST", f"object/list/{bucket}", body=body)
        objects = json.loads(response)
        keys.extend(f"{prefix.rstrip('/')}/{item['name']}" for item in objects)
        if len(objects) < 1000:
            return keys
        offset += len(objects)


def model_artifact_bytes(name):
    if name not in MODEL_ARTIFACTS and name != "evaluation_metrics.json":
        raise ValueError("Unknown model artifact.")
    if current_app.config["STORAGE_BACKEND"] == "supabase":
        return get_object(f"models/{name}")

    path = os.path.join(current_app.config["MODEL_DIR"], name)
    with open(path, "rb") as file:
        return file.read()


def ensure_model_artifacts():
    if current_app.config["STORAGE_BACKEND"] == "local":
        return current_app.config["MODEL_DIR"]

    model_dir = os.path.join(tempfile.gettempdir(), "fresh-scan-models")
    os.makedirs(model_dir, exist_ok=True)
    for name in MODEL_ARTIFACTS:
        path = os.path.join(model_dir, name)
        if os.path.isfile(path):
            continue
        contents = get_object(f"models/{name}")
        file_descriptor, temporary_path = tempfile.mkstemp(dir=model_dir)
        try:
            with os.fdopen(file_descriptor, "wb") as file:
                file.write(contents)
            os.replace(temporary_path, path)
        finally:
            if os.path.exists(temporary_path):
                os.remove(temporary_path)
    return model_dir


def model_artifact_available(name):
    if current_app.config["STORAGE_BACKEND"] == "local":
        return os.path.isfile(os.path.join(current_app.config["MODEL_DIR"], name))
    return f"models/{name}" in list_objects("models/")
