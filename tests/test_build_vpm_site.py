from base64 import b64decode
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from tools.build_vpm_site import add_github_downloads, build, project_index, render_page


def read_listing_data(output):
    declaration = (output / "app.js").read_text(encoding="utf-8").splitlines()[0]
    serialized = declaration.removeprefix("const listing = JSON.parse(").removesuffix(");")
    return json.loads(json.loads(serialized))


SOURCE_URL = "https://example.org/vpm/index.json?a=1&b=2"
PACKAGE = "com.example.package"


def index_for(versions):
    return {"name": "Unity package listing", "url": SOURCE_URL, "packages": {PACKAGE: {"versions": versions}}}


class BuildVpmSiteTests(unittest.TestCase):
    def test_sdk_packages_have_their_own_project_types(self):
        index = index_for({})
        index["packages"] = {
            "com.vrchat." + sdk: {"versions": {"1.0.0": {}}}
            for sdk in ("base", "avatars", "worlds")
        }
        result = project_index(index, {})
        self.assertEqual({p["id"]: p["type"] for p in result["packages"]}, {
            "com.vrchat.base": "any", "com.vrchat.avatars": "avatars", "com.vrchat.worlds": "worlds",
        })

    def test_stable_beats_prerelease_of_the_same_version_and_keeps_vpm_metadata(self):
        index = index_for({
            "1.10.0-alpha.2": {"displayName": "Preview"},
            "1.2.0": {"displayName": "Older"},
            "1.10.0": {
                "displayName": "Unity package",
                "vpmDependencies": {"com.vrchat.avatars": "^3.0.0", "com.vrchat.worlds": "^3.0.0"},
                "dependencies": {"com.unity.timeline": "1.0.0"},
                "author": {"name": "Author", "url": "https://example.org/author"},
                "url": "https://example.org/release.zip",
                "keywords": ["avatar", "tools"],
                "license": "MIT",
                "licensesUrl": "https://example.org/license",
                "documentationUrl": "https://example.org/docs",
                "changelogUrl": "javascript:alert(1)",
            },
        })

        row, = project_index(index, {})["packages"]
        self.assertEqual(row, {
            "id": PACKAGE,
            "displayName": "Unity package",
            "description": "",
            "version": "1.10.0",
            "downloadUrl": "https://example.org/release.zip",
            "authorName": "Author",
            "authorUrl": "https://example.org/author",
            "dependencies": {"com.vrchat.avatars": "^3.0.0", "com.vrchat.worlds": "^3.0.0"},
            "keywords": ["avatar", "tools"],
            "license": "MIT",
            "licenseUrl": "https://example.org/license",
            "documentationUrl": "https://example.org/docs",
            "changelogUrl": "",
            "type": "avatars",
        })

    def test_social_metadata_uses_listing_directory_and_published_banner(self):
        data = project_index(index_for({"1.0.0": {}}), {})
        data.update(packages=[], sourceUrl="https://example.org/tools/index.json", description='A "tool" & more')
        page = render_page(data, "$page_url $preview_image $listing_description", {"bannerUrl": "assets/banner.png"})
        self.assertEqual(page, 'https://example.org/tools/ <meta property="og:image" content="https://example.org/tools/assets/banner.png"> A &quot;tool&quot; &amp; more')
        self.assertEqual(render_page(data, "$preview_image"), "")

    def test_older_stable_beats_higher_prerelease(self):
        index = index_for({"0.8.0": {}, "0.9.0": {}, "1.0.0-beta.10": {}})
        row, = project_index(index, {})["packages"]
        self.assertEqual(row["version"], "0.9.0")

    def test_highest_prerelease_uses_its_own_dependencies(self):
        index = index_for({
            "1.0.0-beta.2": {},
            "1.0.0-beta.10": {"vpmDependencies": {"com.vrchat.worlds": "^3.0.0"}},
            "1.0.0-beta.015": {},
        })
        row, = project_index(index, {})["packages"]
        self.assertEqual((row["version"], row["type"]), ("1.0.0-beta.10", "worlds"))

    def test_equal_semver_precedence_preserves_source_order(self):
        index = index_for({"1.0.0+first": {}, "1.0.0+second": {}, "0.9.0": {}})
        row, = project_index(index, {})["packages"]
        self.assertEqual(row["version"], "1.0.0+first")

    def test_repository_links_encode_the_real_index_url_and_reject_unsafe_urls(self):
        index = index_for({"1.0.0": {
            "url": "javascript:alert(1)",
            "author": {"name": "Author", "url": "https://user:password@example.org/"},
            "licensesUrl": "https://example.org\\@example.com/",
        }})
        config = {
            "url": "https://example.com/another-index.json",
            "author": {"name": "Publisher", "url": "https://example.org/", "email": "publisher@example.org"},
            "description": "Configured metadata",
            "infoLink": {"text": "Details", "url": "https://example.org/details"},
        }
        data = project_index(index, config)
        self.assertEqual(data["description"], "Configured metadata")
        self.assertEqual(data["publisher"], "Publisher")
        self.assertEqual(data["publisherEmail"], "publisher@example.org")
        self.assertEqual(data["informationUrl"], "https://example.org/details")
        self.assertEqual(data["sourceUrl"], SOURCE_URL)
        link = urlsplit(data["vccAddUrl"])
        self.assertEqual((link.scheme, link.netloc, link.path), ("vcc", "vpm", "/addRepo"))
        self.assertEqual(parse_qs(link.query), {"url": [SOURCE_URL]})
        self.assertNotIn("alcomdAddUrl", data)
        self.assertIn('title="publisher@example.org"', render_page({**data, "packages": []}, "$publisher"))
        row, = data["packages"]
        self.assertFalse(row["downloadUrl"] or row["authorUrl"] or row["licenseUrl"])

    def test_info_link_uses_only_its_configured_url_text_and_icon(self):
        index = index_for({})
        template = '$information_url | $information_text | $information_icon'
        for info, expected in [
            ({"url": "https://github.com/owner/repo", "text": "Review <source>"},
             "https://github.com/owner/repo | Review &lt;source&gt; | github"),
            ({"url": "https://github.com.example.org/guide", "text": "Read the manual"},
             "https://github.com.example.org/guide | Read the manual | website"),
            ({"url": "https://example.org/guide"}, " |  | website"),
            ({"url": "javascript:alert(1)", "text": "Invalid address"}, " | Invalid address | website"),
            ({}, " |  | website"),
        ]:
            with self.subTest(info=info):
                data = project_index(index, {"infoLink": info})
                self.assertEqual(render_page(data, template), expected)

    def test_theme_is_taken_from_source_metadata(self):
        index = index_for({})
        index["theme"] = {"variant": "monochrome"}
        self.assertNotIn("theme", project_index(index, {}))

        with self.assertRaisesRegex(ValueError, r"theme\.color is required"):
            project_index(index, {"theme": {"variant": "monochrome"}})

        theme = {"color": "#5F8A62", "variant": "tonal-spot"}
        self.assertEqual(project_index(index, {"theme": theme})["theme"], theme)
        with self.assertRaisesRegex(ValueError, "theme must be an object"):
            project_index(index, {"theme": {"seed": "#5F8A62"}})

    def test_publisher_localizations_come_from_the_index_and_selected_package_version(self):
        package_localizations = {
            "en-GB": {"displayName": "Utilities"},
            "ja-JP": {"description": "ツールです。"},
            "zh-CN": {"displayName": "Tools"},
        }
        index = index_for({
            "1.0.0": {"displayName": "Old tools", "localizations": {"zh-CN": {"displayName": "旧工具"}}},
            "2.0.0": {"displayName": "Tools", "localizations": package_localizations},
        })
        index["description"] = "Indexed listing description"
        index["localizations"] = {"zh-CN": {"description": "示例软件包。"}}
        config = {
            "description": "Configuration description",
            "infoLink": {"url": "https://example.org/guide", "text": "Project guide"},
            "localizations": {"ja-JP": {"name": "設定のタイトル"}},
            "packages": [{"name": PACKAGE, "localizations": {"zh-CN": {"displayName": "配置工具"}}}],
        }
        raw = json.dumps(index, ensure_ascii=False, indent=2).encode("utf-8") + b"\r\n"
        with TemporaryDirectory() as scratch:
            directory = Path(scratch)
            original = directory / "index.json"
            original.write_bytes(raw)
            source = directory / "source.json"
            source.write_text(json.dumps(config), encoding="utf-8")
            output = directory / "site"
            build(original, output, source)
            self.assertEqual((output / "index.json").read_bytes(), raw)
            page = read_listing_data(output)
            row, = page["packages"]
            self.assertEqual(row["version"], "2.0.0")
            self.assertEqual(page["description"], "Indexed listing description")
            self.assertEqual(page["localizations"], index["localizations"])
            self.assertEqual(row["localizations"], package_localizations)
            self.assertIn("Project guide", (output / "index.html").read_text(encoding="utf-8"))

    def test_theme_images_are_published_without_changing_the_vpm_index(self):
        png = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9xsAAAAASUVORK5CYII=")
        index = index_for({"1.0.0": {"displayName": "Tools"}})
        index["bannerUrl"] = "https://example.org/index-banner.png"
        raw = json.dumps(index).encode()
        config = {
            "bannerUrl": "light.png",
            "bannerDarkUrl": "https://example.org/dark.avif?a=1&b=2",
            "faviconUrl": "light.png",
            "faviconDarkUrl": "dark.png",
        }
        with TemporaryDirectory() as scratch:
            directory = Path(scratch)
            source = directory / "source.json"
            original = directory / "index.json"
            original.write_bytes(raw)
            (directory / "light.png").write_bytes(png)
            (directory / "dark.png").write_bytes(png)
            source.write_text(json.dumps(config), encoding="utf-8")
            output = directory / "site"
            build(original, output, source)
            page = (output / "index.html").read_text(encoding="utf-8")
            self.assertEqual((output / "index.json").read_bytes(), raw)
            self.assertEqual(
                sorted(path.name for path in (output / "assets").iterdir()),
                ["banner.png", "favicon-dark.png", "favicon.png"],
            )
            self.assertIn('--listing-banner: url(&quot;assets/banner.png&quot;)', page)
            self.assertIn('--listing-banner-dark: url(&quot;https://example.org/dark.avif?a=1&amp;b=2&quot;)', page)
            self.assertIn('data-light-href="assets/favicon.png" data-dark-href="assets/favicon-dark.png"', page)
            del config["bannerUrl"]
            source.write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "bannerDarkUrl requires bannerUrl"):
                build(original, directory / "invalid", source)

    def test_single_package_indexes_use_display_metadata_and_keep_all_versions(self):
        second_id = "com.example.second"
        index = index_for({
            "1.0.0": {
                "displayName": "Earlier name", "description": "Earlier description",
                "url": "https://example.org/old.zip", "zipSHA256": "a" * 64,
            },
            "2.0.0": {
                "displayName": "Featured package", "description": "Featured description",
                "author": {"name": "Package author"},
                "url": "https://example.org/latest.zip", "zipSHA256": "b" * 64,
                "localizations": {
                    "zh-CN": {"displayName": "包名"},
                    "ja-JP": {"description": "パッケージの説明"},
                },
            },
        })
        index.update(id="com.example.repository", author="Repository author", description="Repository description")
        index["packages"][second_id] = {"versions": {"1.0.0": {"displayName": "Without description"}}}
        raw = json.dumps(index, ensure_ascii=False).encode()
        with TemporaryDirectory() as scratch:
            directory = Path(scratch)
            original = directory / "index.json"
            original.write_bytes(raw)
            output = directory / "site"
            build(original, output)
            self.assertEqual((output / "index.json").read_bytes(), raw)

            first = json.loads((output / PACKAGE / "index.json").read_bytes())
            second = json.loads((output / second_id / "index.json").read_bytes())
            self.assertEqual(first["packages"], {PACKAGE: index["packages"][PACKAGE]})
            self.assertEqual(second["packages"], {second_id: index["packages"][second_id]})
            self.assertEqual(first["name"], "Featured package")
            self.assertEqual(first["description"], "Featured description")
            self.assertEqual(first["author"], "Package author")
            self.assertEqual(first["localizations"], {
                "zh-CN": {"name": "包名"}, "ja-JP": {"description": "パッケージの説明"},
            })
            self.assertNotIn("description", second)
            self.assertNotIn("localizations", second)
            self.assertEqual(second["author"], "Repository author")
            self.assertEqual(len({first["id"], second["id"], index["id"]}), 3)
            self.assertEqual(first["url"], f"https://example.org/vpm/{PACKAGE}/index.json")
            self.assertEqual(second["url"], f"https://example.org/vpm/{second_id}/index.json")

            directory_data = read_listing_data(output)
            page = (output / "index.html").read_text(encoding="utf-8")
            self.assertIn('<script type="module" src="app.js" blocking="render"></script>', page)
            self.assertIn("createElement(DesktopList, ", (output / "app.js").read_text(encoding="utf-8"))
            self.assertFalse((output / "listing.js").exists())
            self.assertFalse((output / "listing-data.js").exists())
            self.assertIn(f'id="add-to-vcc" href="{project_index(index, {})["vccAddUrl"]}"', page)
            row_urls = [parse_qs(urlsplit(row["vccAddUrl"]).query)["url"][0] for row in directory_data["packages"]]
            self.assertEqual(row_urls, [first["url"], second["url"]])
            self.assertEqual([row["sourceUrl"] for row in directory_data["packages"]], row_urls)

            # Version selection and display metadata can change without moving the repository.
            index["packages"][PACKAGE]["versions"].pop("2.0.0")
            original.write_text(json.dumps(index), encoding="utf-8")
            rebuilt = directory / "rebuilt"
            build(original, rebuilt)
            previous = json.loads((rebuilt / PACKAGE / "index.json").read_bytes())
            self.assertEqual((previous["id"], previous["url"]), (first["id"], first["url"]))
            self.assertEqual(previous["name"], "Earlier name")

    def test_single_package_indexes_do_not_write_over_site_files_or_escape_the_output(self):
        cases = (
            (("assets",), "Package ID 'assets' conflicts with site path 'assets'"),
            (("App.JS",), "Package ID 'App.JS' conflicts with site path 'app.js'"),
            (("material.js",), "Package ID 'material.js' conflicts with site path 'material.js'"),
            (("material-licenses.txt",), "Package ID 'material-licenses.txt' conflicts with site path 'material-licenses.txt'"),
            (("desktop-list.css",), "Package ID 'desktop-list.css' conflicts with site path 'desktop-list.css'"),
            (("con.example",), "Package ID 'con.example' cannot be used as a directory name"),
            (("../../outside",), "Package ID '../../outside' cannot be used as a directory name"),
            (("com.example.",), "Package ID 'com.example.' cannot be used as a directory name"),
            ((PACKAGE, PACKAGE.upper()), f"Package ID '{PACKAGE.upper()}' conflicts with site path '{PACKAGE}'"),
        )
        with TemporaryDirectory() as scratch:
            directory = Path(scratch)
            original = directory / "index.json"
            output = directory / "site"
            for package_ids, error in cases:
                with self.subTest(ids=package_ids):
                    index = index_for({})
                    index["packages"] = {
                        package_id: {"versions": {"1.0.0": {"displayName": package_id}}}
                        for package_id in package_ids
                    }
                    original.write_text(json.dumps(index), encoding="utf-8")
                    with self.assertRaises(ValueError) as failure:
                        build(original, output)
                    self.assertEqual(str(failure.exception), error)
                    self.assertFalse(output.exists())
            self.assertFalse((directory / "outside").exists())

    def test_github_downloads_require_uploaded_assets_in_the_zip_release(self):
        releases = "https://github.com/Example/Tools/releases/download/"

        def asset(tag, name, *, state="uploaded", escaped_name=None):
            return {"name": name, "state": state, "browser_download_url": f"{releases}{tag}/{escaped_name or name}"}

        tag = "v1.0.0"
        zip_asset = asset(tag, "With space.zip", escaped_name="With%20space.zip")
        unity_asset = asset(tag, "With space.unitypackage", escaped_name="With%20space.unitypackage")
        only_zip = asset(tag, "only.zip")
        release = {"draft": False, "assets": [
            zip_asset, unity_asset, only_zip,
            asset("v0.9.0", "only.unitypackage"),
            asset(tag, "only.unitypackage", state="starter"),
            asset(tag, "Only.unitypackage"),
            asset(tag, "unlisted.unitypackage"),
        ]}
        packages = [
            {"downloadUrl": entry["browser_download_url"]}
            for entry in (zip_asset, only_zip, asset(tag, "unlisted.zip"))
        ]
        with patch("tools.build_vpm_site.urlopen") as request:
            request.return_value.__enter__.return_value.read.return_value = json.dumps(release).encode()
            add_github_downloads(packages, None)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.args[0].full_url, "https://api.github.com/repos/example/tools/releases/tags/v1.0.0")
        self.assertEqual(packages[0]["unityPackageUrl"], unity_asset["browser_download_url"])
        self.assertNotIn("unityPackageUrl", packages[1])
        self.assertNotIn("unityPackageUrl", packages[2])

    def test_local_release_changes_only_the_website_data(self):
        base_url = "http://127.0.0.1:8000/demo/"
        index = index_for({"1.0.0": {"url": f"{base_url}releases/example.zip"}})
        index["url"] = f"{base_url}index.json"
        raw = json.dumps(index, indent=2).encode("utf-8") + b"\r\n"
        with TemporaryDirectory() as scratch:
            directory = Path(scratch)
            original = directory / "index.json"
            original.write_bytes(raw)
            assets = directory / "assets"
            assets.mkdir()
            (assets / "example.zip").touch()
            for name in ("zip-only", "both"):
                if name == "both":
                    (assets / "example.unitypackage").touch()
                output = directory / name
                build(original, output, local_release=assets)
                self.assertEqual((output / "index.json").read_bytes(), raw)
                row, = read_listing_data(output)["packages"]
                expected = f"{base_url}releases/example.unitypackage" if name == "both" else None
                self.assertEqual(row.get("unityPackageUrl"), expected)

    def test_site_keeps_the_complete_vpm_index_and_escapes_html(self):
        index = index_for({"1.0.0": {"displayName": "<Unity>", "url": "https://example.org/release.zip"}, "0.1.0": {}})
        index["name"] = "<VPM>"
        index["author"] = "</script><test>"
        raw = json.dumps(index, indent=2).encode("utf-8") + b"\r\n"
        with TemporaryDirectory() as scratch:
            directory = Path(scratch)
            original = directory / "index.json"
            original.write_bytes(raw)
            for name in ("first", "second"):
                output = directory / name
                build(original, output)
                self.assertEqual((output / "index.json").read_bytes(), raw)
                page = (output / "index.html").read_text(encoding="utf-8")
                self.assertIn("&lt;VPM&gt;", page)
                self.assertIn("&lt;Unity&gt;", page)
                self.assertNotIn("<Unity>", page)
                self.assertNotIn("</script><test>", page)
                self.assertEqual(read_listing_data(output)["publisher"], "</script><test>")
            self.assertEqual(
                read_listing_data(directory / "first"),
                read_listing_data(directory / "second"),
            )


if __name__ == "__main__":
    unittest.main()
