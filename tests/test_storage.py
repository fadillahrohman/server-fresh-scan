import unittest
from unittest.mock import Mock, patch

from flask import Flask

from app.storage import get_object, put_object


class SupabaseStorageTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.config.update(
            STORAGE_BACKEND="supabase",
            SUPABASE_URL="https://project.supabase.co",
            SUPABASE_SERVICE_ROLE_KEY="server-secret",
            SUPABASE_STORAGE_BUCKET="fresh-scan",
        )
        self.context = app.app_context()
        self.context.push()

    def tearDown(self):
        self.context.pop()

    @patch("app.storage.urlopen")
    def test_upload_and_download_use_private_storage_api(self, mock_urlopen):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b"stored image"
        mock_urlopen.return_value = response

        put_object("images/scan.jpg", b"stored image", "image/jpeg")
        upload_request = mock_urlopen.call_args.args[0]
        self.assertEqual(
            upload_request.full_url,
            "https://project.supabase.co/storage/v1/object/fresh-scan/images/scan.jpg",
        )
        self.assertEqual(upload_request.data, b"stored image")
        self.assertEqual(upload_request.get_header("Content-type"), "image/jpeg")
        self.assertEqual(upload_request.get_header("X-upsert"), "true")
        self.assertEqual(upload_request.get_header("Authorization"), "Bearer server-secret")

        self.assertEqual(get_object("images/scan.jpg"), b"stored image")
        download_request = mock_urlopen.call_args.args[0]
        self.assertEqual(download_request.get_method(), "GET")


if __name__ == "__main__":
    unittest.main()
