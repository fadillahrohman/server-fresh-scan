import json

from flask import Blueprint, jsonify, request
from sqlalchemy import func

from app.errors import ApiError
from app.extensions import db
from app.models import Feedback, ScanHistory
from app.storage import model_artifact_bytes


feedback_bp = Blueprint("feedback", __name__)

FRESHNESS_CLASSES = {"segar", "kurang_segar", "busuk"}
STATUS_TO_CLASS = {"Segar": "segar", "Kurang segar": "kurang_segar", "Busuk": "busuk"}


def serialize_feedback(feedback):
    return {
        "id": feedback.id,
        "scan_id": feedback.scan_id,
        "svm_predicted": feedback.svm_predicted,
        "rf_predicted": feedback.rf_predicted,
        "final_predicted": feedback.final_predicted,
        "correct_status": feedback.correct_status,
        "notes": feedback.notes,
        "created_at": feedback.created_at.isoformat() if feedback.created_at else None,
    }


@feedback_bp.post("/feedback")
def create_feedback():
    body = request.get_json(silent=True) or {}
    scan_id = body.get("scan_id")
    user_id = (body.get("user_id") or "").strip()
    correct_status = body.get("correct_status")
    notes = body.get("notes")

    if not isinstance(scan_id, int) or isinstance(scan_id, bool):
        raise ApiError("scan_id wajib berupa angka. Simpan hasil scan terlebih dahulu.", 400)
    if not user_id:
        raise ApiError("user_id wajib diisi.", 400)
    if correct_status not in FRESHNESS_CLASSES:
        raise ApiError("correct_status harus salah satu dari: segar, kurang_segar, busuk.", 400)
    if notes is not None and not isinstance(notes, str):
        raise ApiError("notes harus berupa teks.", 400)

    scan = db.session.get(ScanHistory, scan_id)
    if scan is None or scan.user_id != user_id:
        raise ApiError("Riwayat scan tidak ditemukan.", 404)

    feedback = Feedback(
        scan_id=scan.id,
        svm_predicted=scan.svm_class,
        rf_predicted=scan.rf_class,
        final_predicted=scan.final_status,
        correct_status=correct_status,
        notes=(notes or "").strip() or None,
    )
    db.session.add(feedback)
    db.session.commit()
    return jsonify({"status": "success", "data": serialize_feedback(feedback)}), 201


def _accuracy(correct, total):
    return round(correct / total, 4) if total else None


@feedback_bp.get("/evaluation/summary")
def evaluation_summary():
    rows = db.session.query(
        Feedback.svm_predicted, Feedback.rf_predicted, Feedback.final_predicted,
        Feedback.correct_status,
    ).all()
    total = len(rows)
    svm_correct = sum(r.svm_predicted == r.correct_status for r in rows)
    rf_correct = sum(r.rf_predicted == r.correct_status for r in rows)
    decided = [r for r in rows if r.final_predicted in STATUS_TO_CLASS]
    final_correct = sum(STATUS_TO_CLASS[r.final_predicted] == r.correct_status for r in decided)

    offline = None
    try:
        offline = json.loads(model_artifact_bytes("evaluation_metrics.json"))
    except FileNotFoundError:
        offline = None

    status_counts = dict(
        db.session.query(ScanHistory.final_status, func.count(ScanHistory.id))
        .group_by(ScanHistory.final_status)
        .all()
    )

    return jsonify(
        {
            "status": "success",
            "data": {
                "feedback": {
                    "total": total,
                    "svm_accuracy": _accuracy(svm_correct, total),
                    "rf_accuracy": _accuracy(rf_correct, total),
                    "final_accuracy": _accuracy(final_correct, len(decided)),
                    "final_undecided": total - len(decided),
                },
                "saved_scans": {
                    "total": sum(status_counts.values()),
                    "by_status": status_counts,
                },
                "offline_evaluation": offline,
            },
        }
    ), 200
