import unittest

from app import create_app
from app.commands import register_commands
from app.extensions import db
from app.services.ai.forward_chaining import evaluate_forward_chaining


class ForwardChainingTests(unittest.TestCase):
    def setUp(self):
        class TestConfig:
            TESTING = True
            SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
            SQLALCHEMY_TRACK_MODIFICATIONS = False
            CORS_ORIGINS = ["*"]

        self.app = create_app(TestConfig)
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        result = self.app.test_cli_runner().invoke(args=["seed-data"])
        self.assertEqual(result.exit_code, 0, result.output)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def infer(self, svm_class, rf_class, svm_confidence=0.8, rf_confidence=0.8,
              dark_spot_ratio=5, fruit_slug="apel", dominant_color="merah"):
        return evaluate_forward_chaining(
            {"predicted_class": svm_class, "confidence": svm_confidence},
            {"predicted_class": rf_class, "confidence": rf_confidence},
            dark_spot_ratio,
            fruit_slug,
            dominant_color,
        )

    def test_agreement_produces_fresh_status_and_recommendation(self):
        result = self.infer("segar", "segar")
        self.assertEqual(result["final_status"], "Segar")
        self.assertEqual([rule["code"] for rule in result["fired_rules"]], ["R0-A", "R2", "R6"])
        self.assertAlmostEqual(result["combined_confidence"], 0.9)
        self.assertFalse(result["requires_retake"])

    def test_high_spot_ratio_corrects_banana_to_less_fresh_recommendation(self):
        result = self.infer(
            "segar", "segar", dark_spot_ratio=14.8,
            fruit_slug="pisang", dominant_color="cokelat",
        )
        self.assertEqual(result["final_status"], "Kurang segar")
        self.assertEqual([rule["code"] for rule in result["fired_rules"]], ["R0-A", "R3", "R7"])
        self.assertIn("smoothie", result["recommendation"])

    def test_model_disagreement_stops_with_retake(self):
        result = self.infer("segar", "kurang_segar")
        self.assertEqual(result["final_status"], "Tidak pasti")
        self.assertEqual([rule["code"] for rule in result["fired_rules"]], ["R0-B"])
        self.assertTrue(result["requires_retake"])

    def test_low_confidence_stops_before_status_classification(self):
        result = self.infer("segar", "segar", svm_confidence=0.4, rf_confidence=0.4)
        self.assertEqual(result["final_status"], "Tidak dapat ditentukan")
        self.assertEqual([rule["code"] for rule in result["fired_rules"]], ["R0-A", "R1"])
        self.assertTrue(result["requires_retake"])

    def test_busuk_status_gets_food_safety_recommendation(self):
        result = self.infer("busuk", "busuk")
        self.assertEqual(result["final_status"], "Busuk")
        self.assertEqual(result["fired_rules"][-1]["code"], "R8")
        self.assertIn("Tidak layak", result["recommendation"])

    def test_less_fresh_prediction_gets_general_recommendation(self):
        result = self.infer("kurang_segar", "kurang_segar", fruit_slug="jeruk")
        self.assertEqual(result["final_status"], "Kurang segar")
        self.assertEqual([rule["code"] for rule in result["fired_rules"]], ["R0-A", "R4"])
        self.assertIn("Konsumsi segera", result["recommendation"])

    def test_confidence_outside_range_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "confidence must be a number"):
            self.infer("segar", "segar", svm_confidence=1.1)

    def test_supabase_connection_enables_tls_by_default(self):
        class SupabaseConfig:
            SQLALCHEMY_DATABASE_URI = "postgresql://postgres:password@db.example.supabase.co/postgres"
            CORS_ORIGINS = ["*"]

        app = create_app(SupabaseConfig)
        with app.app_context():
            driver = db.engine.dialect.driver
            _, connect_args = db.engine.dialect.create_connect_args(db.engine.url)

        self.assertEqual(driver, "psycopg2")
        self.assertEqual(connect_args["sslmode"], "require")

    def test_supabase_storage_rejects_publishable_key(self):
        class SupabaseConfig:
            SQLALCHEMY_DATABASE_URI = "postgresql://postgres:password@db.example.supabase.co/postgres"
            STORAGE_BACKEND = "supabase"
            SUPABASE_URL = "https://example.supabase.co"
            SUPABASE_SERVICE_ROLE_KEY = "sb_publishable_not-a-secret"
            SUPABASE_STORAGE_BUCKET = "fresh-scan"
            CORS_ORIGINS = ["*"]

        with self.assertRaisesRegex(RuntimeError, "is a publishable key"):
            create_app(SupabaseConfig)


if __name__ == "__main__":
    unittest.main()
