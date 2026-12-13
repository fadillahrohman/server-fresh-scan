import threading

from flask import current_app

from app.errors import ApiError
from app.storage import (
    ensure_model_artifacts,
    model_artifact_available,
)


_lock = threading.Lock()
EXTENSION_KEY = "fresh_scan_model"


def get_model():
    """Load the trained model once per app and reuse it for every request."""
    model = current_app.extensions.get(EXTENSION_KEY)
    if model is not None:
        return model

    with _lock:
        model = current_app.extensions.get(EXTENSION_KEY)
        if model is None:
            if not model_artifact_available("model_info.json"):
                current_app.logger.error(
                    "Model artifacts not found for storage backend %s",
                    current_app.config["STORAGE_BACKEND"],
                )
                raise ApiError("Model belum tersedia di server.", 503)
            from fresh_scan_ml.predictor import FreshScanModel

            model_dir = ensure_model_artifacts()
            model = FreshScanModel(model_dir)
            current_app.extensions[EXTENSION_KEY] = model
    return model


def model_available():
    return EXTENSION_KEY in current_app.extensions or model_artifact_available(
        "model_info.json"
    )
