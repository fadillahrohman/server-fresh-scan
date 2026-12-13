"""Classify an uploaded photo, keep the result as "pending", and save it on request.

Only scans the user saves (the "Simpan" button) go into scan_history. Until then
the photo and the result wait in UPLOAD_FOLDER/pending, and expire after
PENDING_SCAN_TTL_HOURS.
"""
import io
import json
import os
import re
import time
import uuid

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError

from app.errors import ApiError
from app.extensions import db
from app.models import Fruit, ScanHistory
from app.services.ai.forward_chaining import evaluate_forward_chaining
from app.services.ml import get_model
from app.storage import delete_object, get_object, list_objects, put_object


TOKEN_PATTERN = re.compile(r"^[0-9a-f]{32}$")
MAX_SAVED_SIDE = 1024


def _pending_path(token):
    return f"pending/{token}.json"


def _image_filename(token):
    return f"{token}.jpg"


def _image_path(filename):
    return f"images/{filename}"


def _open_image(image_bytes):
    try:
        image = Image.open(io.BytesIO(image_bytes))
        image.load()
    except (UnidentifiedImageError, OSError) as error:
        raise ApiError("File harus berupa foto JPG atau PNG yang valid.", 400) from error
    return ImageOps.exif_transpose(image).convert("RGB")


def _store_image(image, token):
    image.thumbnail((MAX_SAVED_SIDE, MAX_SAVED_SIDE))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=85)
    put_object(_image_path(_image_filename(token)), buffer.getvalue(), "image/jpeg")


def _fresh_probability(prediction):
    """Probability of "segar" from a {predicted_class, confidence} prediction."""
    probabilities = prediction.get("probabilities") or {}
    if "segar" in probabilities:
        return float(probabilities["segar"])
    confidence = float(prediction["confidence"])
    return confidence if prediction["predicted_class"] == "segar" else 1 - confidence


def fresh_percentages(svm_prediction, rf_prediction):
    """Average of the SVM and Random Forest "segar" probabilities, as whole percents."""
    fresh = round(
        (_fresh_probability(svm_prediction) + _fresh_probability(rf_prediction)) / 2 * 100
    )
    return fresh, 100 - fresh


def remove_expired_pending():
    ttl_seconds = float(current_app.config["PENDING_SCAN_TTL_HOURS"]) * 3600
    now = time.time()
    for path in list_objects("pending/"):
        if not path.endswith(".json"):
            continue
        try:
            payload = json.loads(get_object(path))
            created_at = payload.get("created_at")
            if current_app.config["STORAGE_BACKEND"] == "local" or created_at is None:
                created_at = os.path.getmtime(
                    os.path.join(current_app.config["UPLOAD_FOLDER"], path)
                )
            if now - float(created_at) < ttl_seconds:
                continue
            token = os.path.basename(path).removesuffix(".json")
            delete_object(path)
            delete_object(_image_path(_image_filename(token)))
        except FileNotFoundError:
            continue


def classify_image(image_bytes):
    image = _open_image(image_bytes)
    prediction = get_model().predict(image_bytes)

    vision = prediction["computer_vision"]
    features = vision["extracted_features"]
    detected = vision["detected_fruit"]
    svm = vision["svm_prediction"]
    rf = prediction["artificial_intelligence"]["random_forest_prediction"]

    inference = evaluate_forward_chaining(
        svm,
        rf,
        features["spot_ratio"],
        detected["slug"],
        features["dominant_color"],
        looks_like_fruit_photo=bool(prediction["looks_like_fruit_photo"]),
    )
    fruit = Fruit.query.filter_by(slug=detected["slug"]).one_or_none()
    fresh, rotten = fresh_percentages(svm, rf)

    token = uuid.uuid4().hex
    result = {
        "scan_token": token,
        "fruit": {
            "id": fruit.id if fruit else None,
            "name": fruit.name if fruit else detected["name"],
            "slug": detected["slug"],
            "confidence": detected["confidence"],
            "fresh_traits": fruit.fresh_traits if fruit else None,
            "storage_tips": fruit.storage_tips if fruit else None,
        },
        "final_status": inference["final_status"],
        "recommendation": inference["recommendation"],
        "requires_retake": inference["requires_retake"],
        "model_agreement": inference["model_agreement"],
        "combined_confidence": round(float(inference["combined_confidence"]), 4),
        "fired_rules": inference["fired_rules"],
        "fresh_percentage": fresh,
        "rotten_percentage": rotten,
        "svm": svm,
        "random_forest": rf,
        "features": {
            "dominant_color": features["dominant_color"],
            "dark_spot_ratio": features["spot_ratio"],
            "looks_like_fruit_photo": bool(prediction["looks_like_fruit_photo"]),
            "object_found": features["object_found"],
            "hsv_mean": features["hsv_mean"],
            "glcm_contrast": features["glcm_contrast"],
            "glcm_homogeneity": features["glcm_homogeneity"],
            "feature_time_ms": features["feature_time_ms"],
        },
        "model_version": prediction["model_version"],
        "image_filename": _image_filename(token),
    }

    _store_image(image, token)
    pending = {"created_at": time.time(), "result": result}
    put_object(
        _pending_path(token),
        json.dumps(pending).encode("utf-8"),
        "application/json",
    )
    remove_expired_pending()
    return result


def save_scan(user_id, token):
    """Move a pending result into scan_history. Saving the same token twice returns the same row."""
    if not TOKEN_PATTERN.match(token or ""):
        raise ApiError("scan_token tidak valid.", 400)

    existing = ScanHistory.query.filter_by(image_path=_image_filename(token)).one_or_none()
    if existing is not None:
        if existing.user_id != user_id:
            raise ApiError("Hasil scan tidak ditemukan atau sudah kedaluwarsa.", 404)
        return existing, False

    path = _pending_path(token)
    try:
        pending = json.loads(get_object(path))
    except FileNotFoundError as error:
        raise ApiError(
            "Hasil scan tidak ditemukan atau sudah kedaluwarsa. Silakan scan ulang.",
            404,
        ) from error
    created_at = pending.get("created_at")
    if created_at is not None and (
        time.time() - float(created_at)
        >= float(current_app.config["PENDING_SCAN_TTL_HOURS"]) * 3600
    ):
        delete_object(path)
        delete_object(_image_path(_image_filename(token)))
        raise ApiError(
            "Hasil scan tidak ditemukan atau sudah kedaluwarsa. Silakan scan ulang.",
            404,
        )
    result = pending.get("result", pending)

    scan = ScanHistory(
        user_id=user_id,
        fruit_id=result["fruit"]["id"],
        svm_class=result["svm"]["predicted_class"],
        svm_confidence=result["svm"]["confidence"],
        svm_time_ms=result["svm"]["inference_time_ms"],
        rf_class=result["random_forest"]["predicted_class"],
        rf_confidence=result["random_forest"]["confidence"],
        rf_time_ms=result["random_forest"]["inference_time_ms"],
        combined_confidence=result["combined_confidence"],
        dark_spot_ratio=result["features"]["dark_spot_ratio"],
        dominant_color=result["features"]["dominant_color"],
        final_status=result["final_status"],
        recommendation=result["recommendation"],
        fired_rules=result["fired_rules"],
        image_path=result["image_filename"],
    )
    db.session.add(scan)
    db.session.commit()
    delete_object(path)
    return scan, True


def delete_scan(scan):
    db.session.delete(scan)
    db.session.commit()
    delete_object(_image_path(scan.image_path))
