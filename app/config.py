import os

from dotenv import load_dotenv


load_dotenv()

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _path_from_env(name, default):
    value = os.getenv(name) or default
    return value if os.path.isabs(value) else os.path.join(BASE_DIR, value)


class Config:
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    STORAGE_BACKEND = os.getenv(
        "STORAGE_BACKEND", "supabase" if os.getenv("VERCEL") else "local"
    ).lower()
    SUPABASE_URL = os.getenv("SUPABASE_URL")
    SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    SUPABASE_STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "fresh-scan")
    CORS_ORIGINS = [
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "*").split(",")
        if origin.strip()
    ]
    MODEL_DIR = _path_from_env("MODEL_DIR", "ml_artifacts")
    UPLOAD_FOLDER = _path_from_env("UPLOAD_FOLDER", "uploads")
    MAX_CONTENT_LENGTH = int(
        os.getenv("MAX_UPLOAD_MB", "4" if os.getenv("VERCEL") else "10")
    ) * 1024 * 1024
    PENDING_SCAN_TTL_HOURS = float(os.getenv("PENDING_SCAN_TTL_HOURS", "24"))


# Defaults for configs that do not set every option (for example the test configs).
DEFAULTS = {
    "SQLALCHEMY_ENGINE_OPTIONS": {"pool_pre_ping": True},
    "STORAGE_BACKEND": os.getenv(
        "STORAGE_BACKEND", "supabase" if os.getenv("VERCEL") else "local"
    ).lower(),
    "SUPABASE_URL": os.getenv("SUPABASE_URL"),
    "SUPABASE_SERVICE_ROLE_KEY": os.getenv("SUPABASE_SERVICE_ROLE_KEY"),
    "SUPABASE_STORAGE_BUCKET": os.getenv("SUPABASE_STORAGE_BUCKET", "fresh-scan"),
    "MODEL_DIR": os.path.join(BASE_DIR, "ml_artifacts"),
    "UPLOAD_FOLDER": os.path.join(BASE_DIR, "uploads"),
    "MAX_CONTENT_LENGTH": int(
        os.getenv("MAX_UPLOAD_MB", "4" if os.getenv("VERCEL") else "10")
    ) * 1024 * 1024,
    "PENDING_SCAN_TTL_HOURS": 24,
}
