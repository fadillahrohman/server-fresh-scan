import mimetypes
import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask

from app.storage import MODEL_ARTIFACTS, put_object


MODEL_FILES = (*MODEL_ARTIFACTS, "evaluation_metrics.json")


def main():
    load_dotenv()
    required = ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY")
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise RuntimeError(f"Missing environment variables: {', '.join(missing)}")

    app = Flask(__name__)
    app.config.update(
        STORAGE_BACKEND="supabase",
        SUPABASE_URL=os.environ["SUPABASE_URL"],
        SUPABASE_SERVICE_ROLE_KEY=os.environ["SUPABASE_SERVICE_ROLE_KEY"],
        SUPABASE_STORAGE_BUCKET=os.getenv("SUPABASE_STORAGE_BUCKET", "fresh-scan"),
    )
    model_dir = Path(__file__).resolve().parents[1] / "ml_artifacts"
    with app.app_context():
        for name in MODEL_FILES:
            path = model_dir / name
            if not path.is_file():
                raise FileNotFoundError(f"Required model artifact is missing: {path}")
            content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
            put_object(f"models/{name}", path.read_bytes(), content_type)
            print(f"Uploaded {name}")


if __name__ == "__main__":
    main()
