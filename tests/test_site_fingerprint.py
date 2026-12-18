from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.site_fingerprint import prepare_site


class SiteFingerprintTests(unittest.TestCase):
    @patch("tools.site_fingerprint.download")
    def test_schedule_compares_paths_and_bytes_but_manual_rebuilds_always_publish(self, fetch):
        with TemporaryDirectory() as directory:
            site = Path(directory)
            (site / "index.json").write_bytes(b'{"url":"https://example.org/project/index.json"}')
            assets = site / "assets"
            assets.mkdir()
            logo = assets / "logo.png"
            logo.write_bytes(b"image")
            self.assertTrue(prepare_site(site, False))
            fetch.assert_not_called()
            fetch.return_value = (site / "site.sha256").read_bytes()
            self.assertFalse(prepare_site(site, True))
            fetch.assert_called_once_with("https://example.org/project/site.sha256", limit=64)
            self.assertTrue(prepare_site(site, False))
            logo.write_bytes(b"new")
            self.assertTrue(prepare_site(site, True))
            logo.write_bytes(b"image")
            logo.rename(assets / "icon.png")
            self.assertTrue(prepare_site(site, True))
            fetch.side_effect = OSError("missing marker")
            self.assertTrue(prepare_site(site, True))
