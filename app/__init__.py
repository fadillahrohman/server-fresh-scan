from flask import Flask
from flask_cors import CORS
from sqlalchemy.engine import make_url

from app.config import DEFAULTS, Config
from app.errors import register_error_handlers
from app.extensions import db, migrate
from app import models
from app.commands import register_commands
from app.routes.feedback_routes import feedback_bp
from app.routes.fruit_routes import fruit_bp
from app.routes.health_routes import health_bp
from app.routes.scan_routes import scan_bp


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    for key, value in DEFAULTS.items():
        app.config.setdefault(key, value)
    database_uri = app.config.get("SQLALCHEMY_DATABASE_URI")
    if not database_uri:
        raise RuntimeError(
            "DATABASE_URL is required. Copy .env.example to .env and configure PostgreSQL."
        )
    if not database_uri.startswith(("postgresql://", "postgresql+")) and not app.config.get(
        "TESTING"
    ):
        raise RuntimeError("The application database must use PostgreSQL.")
    if app.config["STORAGE_BACKEND"] not in ("local", "supabase"):
        raise RuntimeError("STORAGE_BACKEND must be either 'local' or 'supabase'.")
    if app.config["STORAGE_BACKEND"] == "supabase" and not all(
        (
            app.config["SUPABASE_URL"],
            app.config["SUPABASE_SERVICE_ROLE_KEY"],
            app.config["SUPABASE_STORAGE_BUCKET"],
        )
    ):
        raise RuntimeError(
            "SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, and "
            "SUPABASE_STORAGE_BUCKET are required for Supabase Storage."
        )
    if (
        app.config["STORAGE_BACKEND"] == "supabase"
        and app.config["SUPABASE_SERVICE_ROLE_KEY"].startswith("sb_publishable_")
    ):
        raise RuntimeError(
            "SUPABASE_SERVICE_ROLE_KEY is a publishable key. Use a Supabase secret "
            "key (sb_secret_...) or legacy service_role key."
        )
    database_url = make_url(database_uri)
    if database_url.drivername == "postgresql":
        database_url = database_url.set(drivername="postgresql+psycopg2")
    if database_url.host and (
        database_url.host.endswith(".supabase.co")
        or database_url.host.endswith(".pooler.supabase.com")
    ) and "sslmode" not in database_url.query:
        database_url = database_url.update_query_dict({"sslmode": "require"})
    app.config["SQLALCHEMY_DATABASE_URI"] = database_url
    db.init_app(app)
    migrate.init_app(app, db)
    CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}})
    app.register_blueprint(health_bp, url_prefix="/api")
    app.register_blueprint(fruit_bp, url_prefix="/api")
    app.register_blueprint(scan_bp, url_prefix="/api")
    app.register_blueprint(feedback_bp, url_prefix="/api")
    register_error_handlers(app)
    register_commands(app)
    return app
