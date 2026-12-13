import re
from io import BytesIO

from flask import Blueprint, jsonify, request, send_file, url_for

from app.errors import ApiError
from app.extensions import db
from app.models import ScanHistory
from app.services.scan_service import (
    classify_image,
    delete_scan,
    fresh_percentages,
    save_scan,
)
from app.storage import get_object


scan_bp = Blueprint("scans", __name__)

MAX_HISTORY = 100
IMAGE_FILENAME_PATTERN = re.compile(r"^[0-9a-f]{32}\.jpg$")


def _image_url(filename):
    return url_for("scans.get_upload", filename=filename, _external=True)


def _user_id(source):
    user_id = (source.get("user_id") or "").strip()
    if not user_id or len(user_id) > 128:
        raise ApiError("user_id wajib diisi (maksimal 128 karakter).", 400)
    return user_id


def serialize_scan(scan):
    svm = {"predicted_class": scan.svm_class, "confidence": float(scan.svm_confidence)}
    rf = {"predicted_class": scan.rf_class, "confidence": float(scan.rf_confidence)}
    fresh, rotten = fresh_percentages(svm, rf)
    return {
        "id": scan.id,
        "user_id": scan.user_id,
        "fruit": (
            {
                "id": scan.fruit.id,
                "name": scan.fruit.name,
                "slug": scan.fruit.slug,
                "fresh_traits": scan.fruit.fresh_traits,
                "storage_tips": scan.fruit.storage_tips,
            }
            if scan.fruit
            else None
        ),
        "final_status": scan.final_status,
        "recommendation": scan.recommendation,
        "fired_rules": scan.fired_rules,
        "fresh_percentage": fresh,
        "rotten_percentage": rotten,
        "svm_class": scan.svm_class,
        "svm_confidence": float(scan.svm_confidence),
        "svm_time_ms": float(scan.svm_time_ms),
        "rf_class": scan.rf_class,
        "rf_confidence": float(scan.rf_confidence),
        "rf_time_ms": float(scan.rf_time_ms),
        "combined_confidence": float(scan.combined_confidence),
        "dark_spot_ratio": float(scan.dark_spot_ratio),
        "dominant_color": scan.dominant_color,
        "image_url": _image_url(scan.image_path),
        "scanned_at": scan.scanned_at.isoformat() if scan.scanned_at else None,
    }


def _owned_scan(scan_id, user_id):
    scan = db.session.get(ScanHistory, scan_id)
    if scan is None or scan.user_id != user_id:
        raise ApiError("Riwayat scan tidak ditemukan.", 404)
    return scan


@scan_bp.post("/classify")
def classify():
    file = request.files.get("image")
    if file is None or not file.filename:
        raise ApiError("Kirim foto sebagai multipart/form-data dengan field 'image'.", 400)
    image_bytes = file.read()
    if not image_bytes:
        raise ApiError("File foto kosong.", 400)

    result = classify_image(image_bytes)
    data = {
        key: value
        for key, value in result.items()
        if key not in ("image_filename", "_created_at")
    }
    data["image_url"] = _image_url(result["image_filename"])
    return jsonify({"status": "success", "data": data}), 200


@scan_bp.get("/history")
def list_history():
    user_id = _user_id(request.args)
    limit = request.args.get("limit", default=50, type=int)
    limit = max(1, min(limit, MAX_HISTORY))
    scans = (
        ScanHistory.query.filter_by(user_id=user_id)
        .order_by(ScanHistory.scanned_at.desc(), ScanHistory.id.desc())
        .limit(limit)
        .all()
    )
    return jsonify({"status": "success", "data": [serialize_scan(s) for s in scans]}), 200


@scan_bp.post("/history")
def create_history():
    body = request.get_json(silent=True) or {}
    user_id = _user_id(body)
    scan, created = save_scan(user_id, body.get("scan_token"))
    return jsonify({"status": "success", "data": serialize_scan(scan)}), (
        201 if created else 200
    )


@scan_bp.get("/history/<int:scan_id>")
def get_history(scan_id):
    scan = _owned_scan(scan_id, _user_id(request.args))
    return jsonify({"status": "success", "data": serialize_scan(scan)}), 200


@scan_bp.delete("/history/<int:scan_id>")
def remove_history(scan_id):
    scan = _owned_scan(scan_id, _user_id(request.args))
    delete_scan(scan)
    return jsonify({"status": "success", "data": {"id": scan_id}}), 200


@scan_bp.get("/uploads/<path:filename>")
def get_upload(filename):
    if not IMAGE_FILENAME_PATTERN.fullmatch(filename):
        raise ApiError("Foto tidak ditemukan.", 404)
    try:
        image = get_object(f"images/{filename}")
    except FileNotFoundError as error:
        raise ApiError("Foto tidak ditemukan.", 404) from error
    return send_file(BytesIO(image), mimetype="image/jpeg")
