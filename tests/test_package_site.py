import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_build_package import create_package, PACKAGE, REPOSITORY, VERSION
from tools.build_package import build
from tools.build_listing import build_listing
from test_vpm_index import NAME, ZIP, archive, source


class PackageCatalogTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.project = Path(directory.name)
        self.folder = create_package(self.project)
        self.page = "https://alice.github.io/MyTool/"
        self.url = f"https://github.com/{REPOSITORY}/releases/download/{VERSION}/{PACKAGE}-{VERSION}.zip"

    def write_source(self):
        config = {
            "name": "Independent catalog", "id": "org.example.catalog",
            "url": self.page + "index.json", "author": {"name": "Team"},
            "githubRepos": [REPOSITORY],
        }
        (self.project / "source.json").write_text(json.dumps(config), encoding="utf-8")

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
        self.write_source()
        build_listing(self.project, site)
        index = json.loads((site / "index.json").read_bytes())
        self.assertEqual(index["packages"][PACKAGE]["versions"][VERSION]["url"], self.url)
        self.assertEqual(index["url"], self.page + "index.json")
        self.assertEqual(index["name"], "Independent catalog")
        self.assertEqual(index["author"], "Team")
        self.assertNotIn("description", index)
        self.assertNotIn("localizations", index)
        data = (site / "app.js").read_text(encoding="utf-8").splitlines()[0]
        self.assertIn(self.url[:-4] + ".unitypackage", data)
        self.assertIn(self.page + PACKAGE + "/index.json", data)
        self.assertTrue((site / "LICENSE-MIT").is_file())
        self.assertTrue((site / "LICENSE-APACHE").is_file())
        self.assertFalse((site / "LICENSE").exists())

    @patch("tools.vpm_index.release_assets")
    @patch("tools.vpm_index.download")
    @patch("tools.build_vpm_site.github_assets", return_value=[])
    def test_one_repository_can_contribute_several_package_ids(self, github_assets, fetch, assets):
        self.write_source()
        assets.return_value = [(self.url, {}), (self.url.replace(PACKAGE, NAME), {})]
        fetch.side_effect = [archive(name=PACKAGE), archive()]
        site = self.project / "site"
        build_listing(self.project, site)
        index = json.loads((site / "index.json").read_bytes())
        self.assertEqual(set(index["packages"]), {PACKAGE, NAME})
        for name in (PACKAGE, NAME):
            self.assertTrue((site / name / "index.json").is_file())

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

    @patch("tools.vpm_index.download")
    def test_catalog_can_list_only_external_packages(self, fetch):

        config = source(ZIP)
        config["theme"] = {"color": "#6CB6FF", "variant": "tonal-spot"}
        (self.project / "source.json").write_text(json.dumps(config), encoding="utf-8")
        fetch.return_value = archive()
        site = self.project / "site"
        build_listing(self.project, site)
        index = json.loads((site / "index.json").read_bytes())
        self.assertEqual(index["url"], config["url"])
        self.assertEqual(index["id"], config["id"])
        self.assertEqual(list(index["packages"]), [NAME])
        self.assertTrue((site / NAME / "index.json").is_file())
        fetch.assert_called_once_with(ZIP)

    @patch("tools.vpm_index.download")
    def test_listing_theme_defaults(self, fetch):
        fetch.return_value = archive()

        def styles(name, **fields):
            config = {**source(ZIP), **fields}
            (self.project / "source.json").write_text(json.dumps(config), encoding="utf-8")
            site = self.project / name
            build_listing(self.project, site)
            return (site / "material-theme.css").read_text(encoding="utf-8")

        baseline = styles("baseline")
        self.assertEqual(styles("empty", theme={}), baseline)
        color = {"color": "#6CB6FF"}
        self.assertEqual(styles("vibrant", theme={**color, "variant": "vibrant"}), baseline)
        tonal = styles("tonal", theme={**color, "variant": "tonal-spot"})
        self.assertNotEqual(tonal, baseline)
        self.assertEqual(styles("color", theme=color), tonal)

    def test_invalid_root_source_never_publishes_the_embedded_package(self):
        source = self.project / "source.json"
        site = self.project / "site"
        for value in ("", "{", "[]", "{}", '{"theme":{"color":"#6CB6FF"}}'):
            source.write_text(value, encoding="utf-8")
            with self.subTest(document=value), self.assertRaises(ValueError):
                build_listing(self.project, site)
            self.assertFalse(site.exists())

    def test_custom_catalog_script_runs_from_the_project_with_the_root_source(self):
        config = {"name": "Catalog", "url": self.page + "index.json", "description": "Custom site"}
        (self.project / "source.json").write_text(json.dumps(config), encoding="utf-8")
        (self.project / "make index.py").write_text(
            "import json, sys\n"
            "from pathlib import Path\n"
            "assert sys.argv[1:4] == ['--config', 'source.json', '--output']\n"
            "data = json.loads(Path(sys.argv[2]).read_bytes())\n"
            "data['packages'] = {'org.sample.tool': {'versions': {'1.0.0': {'version': '1.0.0'}}}}\n"
            "Path(sys.argv[4]).write_text(json.dumps(data), encoding='utf-8')\n", encoding="utf-8",
        )
        site = self.project / "site"
        build_listing(self.project, site, index_script="make index.py", config_flag="--config", indent=2)
        raw = (site / "index.json").read_bytes()
        self.assertIn(b'\n  "name"', raw)
        self.assertEqual(list(json.loads(raw)["packages"]), ["org.sample.tool"])
        self.assertTrue((site / "material-theme.css").is_file())

    @patch("tools.build_listing.subprocess.run")
    @patch("tools.build_listing.make_listing")
    def test_missing_source_skips_all_work(self, make_listing, run):
        (self.folder / "source.json").write_text("{}", encoding="utf-8")
        site = self.project / "dist" / "site"
        for script in (None, "unused.py"):
            with self.subTest(script=script):
                self.assertFalse(build_listing(self.project, site, index_script=script))
                self.assertFalse(site.parent.exists())
        make_listing.assert_not_called()
        run.assert_not_called()

    def test_skipping_preserves_a_previous_site(self):
        site = self.project / "site"
        site.mkdir()
        index = site / "index.json"
        index.write_bytes(b"previous")
        self.assertFalse(build_listing(self.project, site))
        self.assertEqual(index.read_bytes(), b"previous")

    @patch("tools.vpm_index.download")
    def test_only_unpublished_repositories_skip_deployment(self, fetch):
        self.write_source()
        site = self.project / "site"
        for response in (b"[]", b'[{"draft":true}]'):
            fetch.return_value = response
            self.assertFalse(build_listing(self.project, site))
            self.assertFalse(site.exists())
        fetch.return_value = b'[{"draft":false,"assets":[]}]'
        with self.assertRaisesRegex(ValueError, "No VPM"):
            build_listing(self.project, site)
        fetch.side_effect = OSError("unreachable")
        with self.assertRaisesRegex(OSError, "unreachable"):
            build_listing(self.project, site)

    @patch("tools.vpm_index.download", return_value=b"[]")
    def test_unpublished_repository_still_validates_website_settings(self, fetch):
        self.write_source()
        file = self.project / "source.json"
        config = json.loads(file.read_bytes())
        config["bannerUrl"] = "website/missing.png"
        file.write_text(json.dumps(config), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "does not exist"):
            build_listing(self.project, self.project / "site")

    def test_non_file_source_is_an_error(self):
        (self.project / "source.json").mkdir()
        with self.assertRaisesRegex(ValueError, "regular file"):
            build_listing(self.project, self.project / "site")

    def test_missing_project_is_an_error(self):
        with self.assertRaises(FileNotFoundError):
            build_listing(self.project / "missing", self.project / "site")
