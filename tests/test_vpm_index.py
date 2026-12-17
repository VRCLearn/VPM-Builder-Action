import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools.vpm_index import download, make_listing, manifest_from_zip


NAME = "com.example.tools"
ZIP = "https://downloads.example.org/tools.zip"
ASSET = "https://github.com/example/tools/releases/download/release-1/file.zip"


def archive(version="1.0.0", path="package.json", **extra):
    data = BytesIO()
    with ZipFile(data, "w") as output:
        output.writestr(path, json.dumps({"name": NAME, "version": version, **extra}))
    return data.getvalue()


def source(*links):
    return {
        "name": "Tools", "id": "com.example.listing", "author": {"name": "Example"},
        "url": "https://example.org/index.json",
        "packages": [{"name": NAME, "releases": list(links)}] if links else [],
    }


class IndexTests(unittest.TestCase):
    @patch("tools.vpm_index.download")
    def test_combines_paginated_releases_and_direct_links(self, fetch):
        stable = archive(localizations={"ja-JP": {"displayName": "ツール"}}, url="wrong", zipSHA256="wrong")
        preview = archive("2.0.0-beta.10", localizations={}, vpmDependencies={"com.vrchat.worlds": "^3"})
        asset = {"name": "file.zip", "browser_download_url": ASSET, "state": "uploaded",
                 "size": len(preview), "digest": "sha256:" + hashlib.sha256(preview).hexdigest()}
        release = {"assets": [asset, {"state": "uploaded", "name": "file.unitypackage"}], "prerelease": True}
        fetch.side_effect = [json.dumps([{"draft": True}] * 100), json.dumps([release]), preview, stable]
        config = source(ZIP)
        config.update(githubRepos=["example/tools"], localizations={"zh-CN": {"name": "工具"}})
        index = make_listing(config)
        self.assertIn("page=2", fetch.call_args_list[1].args[0])
        self.assertEqual(index["localizations"], config["localizations"])
        versions = index["packages"][NAME]["versions"]
        self.assertEqual(versions["1.0.0"]["url"], ZIP)
        self.assertEqual(versions["1.0.0"]["zipSHA256"], hashlib.sha256(stable).hexdigest())
        self.assertEqual(versions["1.0.0"]["localizations"]["ja-JP"]["displayName"], "ツール")
        self.assertEqual(versions["2.0.0-beta.10"]["vpmDependencies"], {"com.vrchat.worlds": "^3"})
        self.assertNotIn("localizations", versions["2.0.0-beta.10"])

    def test_zip_integrity_and_metadata(self):
        data = archive()
        for asset in ({"size": 0}, {"digest": "sha256:wrong"}):
            with self.subTest(asset=asset), self.assertRaisesRegex(ValueError, "mismatch"):
                manifest_from_zip(data, ZIP, asset)
        nested = archive(path="folder/package.json")
        self.assertIsNone(manifest_from_zip(nested, ASSET, {}))
        for invalid in (nested, b"bad", archive("01.0.0"), archive(name="../bad"), archive(description="a" * 1048576)):
            with self.assertRaises(ValueError):
                manifest_from_zip(invalid, ZIP)
        with self.assertRaisesRegex(ValueError, NAME + "@1.0.0"):
            manifest_from_zip(archive(localizations={"en": {"displayName": "bad"}}), ZIP)

    @patch("tools.vpm_index.download")
    def test_conflicting_versions_and_package_names(self, fetch):
        fetch.return_value = archive()
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            make_listing(source(ZIP, ZIP + "?different"))
        config = source(ZIP)
        config["packages"][0]["name"] = "com.other"
        with self.assertRaisesRegex(ValueError, "Expected com.other"):
            make_listing(config)
        with self.assertRaisesRegex(ValueError, "No VPM"):
            make_listing(source())

    @patch("tools.vpm_index.urllib.request.build_opener")
    @patch.dict(os.environ, GITHUB_TOKEN="test-token")
    def test_credentials_are_scoped_to_api_and_not_forwarded(self, opener):
        request = opener.return_value.open
        request.return_value.__enter__.return_value.read.return_value = b"[]"
        download("https://api.github.com/repos/example/tools/releases", api=True)
        api = request.call_args.args[0]
        self.assertEqual(api.get_header("Authorization"), "Bearer test-token")
        self.assertNotIn("Authorization", api.headers)
        download(ZIP)
        self.assertFalse(request.call_args.args[0].has_header("Authorization"))
        for url in ("http://example.org/file.zip", "https://user@example.org/file.zip"):
            with self.assertRaises(ValueError):
                download(url)
        with self.assertRaises(ValueError):
            download(ZIP, api=True)

    def test_loopback_preview_is_local_and_confined(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "file.zip").write_bytes(archive())
            config = source("http://127.0.0.1:8000/releases/file.zip")
            config["url"] = "http://127.0.0.1:8000/index.json"
            self.assertIn(NAME, make_listing(config, folder)["packages"])
            config["packages"][0]["releases"] = ["http://127.0.0.1:8000/..%2Foutside.zip"]
            with self.assertRaises(ValueError):
                make_listing(config, folder)
