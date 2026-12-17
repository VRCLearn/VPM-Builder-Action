import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_build_package import create_package, PACKAGE, REPOSITORY, VERSION
from tools.build_package import build
from tools.build_listing import build_listing
from tools.package_source import package_source
from tools.vpm_index import make_listing


class SinglePackageTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.project = Path(directory.name)
        self.folder = create_package(self.project)
        self.page = "https://alice.github.io/MyTool/"
        self.url = f"https://github.com/{REPOSITORY}/releases/download/{VERSION}/{PACKAGE}-{VERSION}.zip"

    def test_project_source_maps_display_names_to_catalog_fields(self):
        file = self.folder / "package.json"
        manifest = json.loads(file.read_bytes())
        manifest["localizations"] = {"ja-JP": {"displayName": "ツール"}, "ko-KR": {"description": "도구"}}
        file.write_text(json.dumps(manifest), encoding="utf-8")
        name, config = package_source(self.project, None, REPOSITORY, self.page)
        self.assertEqual(name, PACKAGE)
        self.assertEqual(config["id"], PACKAGE + ".listing")
        self.assertEqual(config["githubRepos"], [REPOSITORY])
        self.assertEqual(config["url"], self.page + "index.json")
        self.assertEqual(config["localizations"], {"ja-JP": {"name": "ツール"}, "ko-KR": {"description": "도구"}})
        for bad in ("http://example.org", None, "https://example.org/#bad"):
            with self.assertRaises(ValueError):
                package_source(self.project, None, REPOSITORY, bad)

    @patch("tools.vpm_index.release_assets")
    @patch("tools.vpm_index.download")
    @patch("tools.build_vpm_site.github_assets")
    def test_built_zip_flows_into_the_index_and_download_menu(self, github_assets, fetch, assets):
        release = self.project / "release"
        build(self.project, release, REPOSITORY, VERSION, check_listing=True)
        file = next(release.glob("*.zip"))
        assets.return_value = [(self.url, {"size": file.stat().st_size})]
        fetch.return_value = file.read_bytes()
        github_assets.return_value = [
            {"name": file.stem + suffix, "browser_download_url": self.url[:-4] + suffix, "state": "uploaded"}
            for suffix in [".zip", ".unitypackage"]
        ]
        site = self.project / "site"
        build_listing(None, site, project=self.project, repository=REPOSITORY, base_url=self.page)
        index = json.loads((site / "index.json").read_bytes())
        self.assertEqual(index["packages"][PACKAGE]["versions"][VERSION]["url"], self.url)
        self.assertEqual(index["url"], self.page + "index.json")
        data = (site / "app.js").read_text(encoding="utf-8").splitlines()[0]
        self.assertIn(self.url[:-4] + ".unitypackage", data)
        self.assertIn(self.page + PACKAGE + "/index.json", data)
        self.assertTrue((site / "LICENSE-MIT").is_file())

    @patch("tools.vpm_index.release_assets")
    @patch("tools.vpm_index.download")
    def test_wrong_package_cannot_replace_the_site(self, fetch, assets):
        build(self.project, self.project / "release", REPOSITORY)
        assets.return_value = [(self.url, {})]
        fetch.return_value = next((self.project / "release").glob("*.zip")).read_bytes()
        _, config = package_source(self.project, None, REPOSITORY, self.page)
        with self.assertRaisesRegex(ValueError, "No VPM"):
            make_listing(config, package_id="com.different.package")

    def test_package_site_preflight_rejects_unlistable_manifests_before_publication(self):
        file = self.folder / "package.json"
        original = json.loads(file.read_bytes())
        output = self.project / "release"
        for fields, message in (
            ({"localizations": {"en": {"displayName": "A"}}}, "language and region"),
            ({"description": None}, "description"),
            ({"description": "a" * 1048576}, "1 MiB"),
            ({"name": "index.json"}, "conflicts with site path"),
        ):
            with self.subTest(reason=message):
                file.write_text(json.dumps({**original, **fields}), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, message):
                    build(self.project, output, REPOSITORY, VERSION, check_listing=True)
                self.assertFalse(output.exists())

    @patch("tools.vpm_index.MAX_ARCHIVE_BYTES", 1)
    def test_archive_download_limit_applies_only_when_building_for_the_site(self):
        output = self.project / "release"
        with self.assertRaisesRegex(ValueError, "listing limit"):
            build(self.project, output, REPOSITORY, check_listing=True)
        self.assertFalse(output.exists())
        build(self.project, output, REPOSITORY)
        self.assertTrue((output / "package.json").is_file())

    def test_customization_cannot_change_repository_or_package_identity(self):
        src = self.project / "source.json"
        src.write_text('{"githubRepos":["someone/else"]}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "display options"):
            build_listing(src, self.project / "site", project=self.project, repository=REPOSITORY, base_url=self.page)
        self.assertFalse((self.project / "site").exists())
