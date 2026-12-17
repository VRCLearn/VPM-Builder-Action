import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.render_index import render


class RenderIndexTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.index = root / "index.json"
        self.source = root / "source.json"
        self.output = root / "site"
        self.source.write_text('{"description":"Tools","localizations":{"ja-JP":{"name":"ツール"}}}', encoding="utf-8")

    def test_apply_listing_metadata_without_replacing_package_data(self):
        packages = {"org.example.tool": {"versions": {"1.0.0": {"name": "org.example.tool"}}}}
        self.index.write_text(json.dumps({"packages": packages}), encoding="utf-8")
        with patch("tools.render_index.build") as build:
            render(self.index, self.source, self.output, 2)
        build.assert_called_once_with(self.index, self.output, self.source, github_releases=True)
        data = json.loads(self.index.read_bytes())
        self.assertEqual(data["packages"], packages)
        self.assertEqual(data["localizations"]["ja-JP"]["name"], "ツール")
        self.assertEqual(data["description"], "Tools")

    def test_empty_index_cannot_replace_an_existing_catalog(self):
        self.index.write_text('{"packages":{"org.example.tool":{"versions":{}}}}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "No VPM package release"):
            render(self.index, self.source, self.output, 4)
        self.assertFalse(self.output.exists())
