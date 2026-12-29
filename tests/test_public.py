"""Check repository defaults without credentials or network requests."""
import os
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import fallback

ROOT = Path(__file__).resolve().parents[1]


class Defaults(TestCase):
    def test_missing_and_invalid_bucket(self):
        for bucket in ("", "https://example.org", "../other", "bucket/name"):
            with patch.dict(os.environ, DISPLAY_BUCKET=bucket):
                with self.assertRaises(ValueError):
                    fallback.storage_base()

    def test_configured_bucket(self):
        with patch.dict(os.environ, DISPLAY_BUCKET="example-display"):
            self.assertEqual(fallback.storage_base(), "https://storage.googleapis.com/example-display/")

    def test_manual_template(self):
        template = (ROOT / "examples/weather.yml.example").read_text()
        self.assertIn("workflow_dispatch:", template)
        self.assertIn("github.event.repository.private == true", template)
        self.assertNotIn("schedule:", template)
        self.assertFalse(any((ROOT / ".github/workflows").glob("*.y*ml")))
