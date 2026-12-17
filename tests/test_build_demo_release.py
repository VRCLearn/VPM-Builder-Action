import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from tools import build_demo_release as demo


class BuildDemoReleaseTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.assets = self.root / "assets"
        demo.build(self.assets)

    def test_example_licenses_match_template(self):
        template = json.loads((demo.ROOT / "package.json").read_bytes())
        lock = json.loads((demo.ROOT / "package-lock.json").read_bytes())
        self.assertEqual(template["license"], "MIT OR Apache-2.0")
        self.assertEqual(lock["packages"][""]["license"], template["license"])
        for path in self.assets.glob("*.zip"):
            with ZipFile(path) as archive:
                manifest = json.loads(archive.read("package.json"))
                self.assertEqual(set(manifest["localizations"]), {"en-US", "zh-CN", "zh-TW", "ja-JP", "ko-KR"})
                self.assertIn("example", manifest["keywords"])
                self.assertEqual(manifest["license"], template["license"])
                self.assertEqual(manifest["licensesUrl"], demo.REPOSITORY_URL + "/blob/main/LICENSE")

    def test_stage_produces_ten_reproducible_attachments(self):
        other = self.root / "other"
        demo.build(other)
        self.assertEqual(len(list(self.assets.iterdir())), 10)
        self.assertEqual(len((self.assets / "SHA256SUMS.txt").read_text().splitlines()), 9)
        for file in self.assets.iterdir():
            self.assertEqual(file.read_bytes(), (other / file.name).read_bytes(), file.name)

    def test_corrupt_attachment_is_rejected_even_with_updated_checksums(self):
        path = next(self.assets.glob("*.zip"))
        path.unlink()
        with ZipFile(path, "x") as archive:
            archive.writestr("package.json", b"{}")
        with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
            demo.verify(self.assets)
        (self.assets / demo.CHECKSUMS).write_bytes(demo.checksums(self.assets))
        with self.assertRaisesRegex(ValueError, "matching root package.json"):
            demo.verify(self.assets)

    def test_local_source_uses_the_same_config_with_loopback_downloads(self):
        remote_path = self.root / "source.json"
        local_path = self.root / "local-source.json"
        origin = "http://127.0.0.1:8000/example/"
        versions = (demo.VERSION, "2.0.0")
        demo.write_config(remote_path, versions)
        demo.write_config(local_path, versions, origin)
        remote = json.loads(remote_path.read_bytes())
        local = json.loads(local_path.read_bytes())
        self.assertEqual(local.pop("url"), f"{origin}index.json")
        remote.pop("url")
        local_packages = local.pop("packages")
        remote_packages = remote.pop("packages")
        self.assertEqual(local, remote)
        self.assertEqual([package["name"] for package in local_packages], [package["name"] for package in remote_packages])
        for package in local_packages:
            self.assertEqual(package["releases"], [
                f"{origin}releases/{package['name']}-{version}.zip" for version in versions
            ])
        with self.assertRaisesRegex(ValueError, "loopback"):
            demo.write_config(local_path, versions, "https://example.org/")

    def test_listing_source_points_to_each_self_published_zip(self):
        config_path = self.root / "source.json"
        demo.write_config(config_path)
        config = json.loads(config_path.read_bytes())
        self.assertEqual(config["githubRepos"], [])
        self.assertEqual(len(config["packages"]), 3)
        for package in config["packages"]:
            name = f"{package['name']}-{demo.VERSION}"
            manifest = json.loads((self.assets / f"{name}.package.json").read_bytes())
            self.assertEqual(package["releases"], [
                f"https://github.com/VRCLearn/Template-VPM-Listing/releases/download/1.0.0/{package['name']}-1.0.0.zip",
            ])
            self.assertEqual(package["releases"][0], manifest["url"])
