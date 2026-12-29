import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, get_ident
import unittest
from urllib.error import HTTPError
from unittest.mock import patch
from zipfile import ZipFile

from tools.vpm_index import Downloads, download, make_listing, manifest_from_zip, retry_delay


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
        pages = iter([json.dumps([{"draft": True}] * 100), json.dumps([release])])
        fetch.side_effect = lambda url, **kw: next(pages) if kw.get("api") else {ASSET: preview, ZIP: stable}[url]
        config = source(ZIP)
        config["author"]["url"] = "https://example.org"
        config["infoLink"] = {"text": "Tools", "url": "https://example.org/tools"}
        config.update(githubRepos=["example/tools"], localizations={"zh-CN": {"name": "工具"}})
        index = make_listing(config)
        self.assertEqual(index["authorUrl"], config["author"]["url"])
        self.assertEqual(index["infoLink"], config["infoLink"])
        self.assertIn("page=2", fetch.call_args_list[1].args[0])
        self.assertEqual(index["localizations"], config["localizations"])
        versions = index["packages"][NAME]["versions"]
        self.assertEqual(versions["1.0.0"]["url"], ZIP)
        self.assertEqual(versions["1.0.0"]["zipSHA256"], hashlib.sha256(stable).hexdigest())
        self.assertEqual(versions["1.0.0"]["localizations"]["ja-JP"]["displayName"], "ツール")
        self.assertEqual(versions["2.0.0-beta.10"]["vpmDependencies"], {"com.vrchat.worlds": "^3"})
        self.assertNotIn("localizations", versions["2.0.0-beta.10"])

    @patch("tools.vpm_index.download")
    def test_imports_selected_versions_without_fetching_archives_or_dependencies(self, fetch):
        url = "https://other.example.org/vpm.json"
        config = dict(source(), vpmRepos=[{"url": url, "packages": [NAME]}])
        versions = {
            v: {"name": NAME, "version": v, "url": ZIP, "zipSHA256": "a" * 64,
                "vpmDependencies": {"org.other": "^1"}, "custom": [1, 2]}
            for v in ("1.0.0", "2.0.0-beta.1")
        }
        packages = {NAME: {"versions": versions}, "org.other": {}}
        fetch.return_value = json.dumps({"packages": packages})
        self.assertEqual(make_listing(config)["packages"], {NAME: packages[NAME]})
        fetch.assert_called_once_with(url, limit=16 * 1024 * 1024)
        stable = make_listing(dict(config, stableOnly=True))
        self.assertEqual(list(stable["packages"][NAME]["versions"]), ["1.0.0"])
        with patch("tools.vpm_index.release_assets", return_value=None):
            config["githubRepos"] = ["alice/first"]
            self.assertEqual(make_listing(config)["packages"][NAME]["versions"], versions)

    @patch("tools.vpm_index.download")
    def test_conflicts_across_sources(self, fetch):
        repo = {"url": "https://other.example.org/vpm.json", "packages": [NAME]}
        data = archive()
        manifest = manifest_from_zip(data, ZIP)
        for conflict in (False, True):
            versions = {"1.0.0": dict(manifest, url=ASSET) if conflict else manifest}
            fetch.side_effect = [data, json.dumps({"packages": {NAME: {"versions": versions}}})]
            config = dict(source(ZIP), vpmRepos=[repo])
            if conflict:
                with self.assertRaisesRegex(ValueError, "Conflicting"):
                    make_listing(config)
            else:
                self.assertEqual(make_listing(config)["packages"][NAME]["versions"], versions)

    @patch("tools.vpm_index.download")
    def test_invalid_repository_inputs_fail_closed(self, fetch):
        repo = {"url": "https://other.example.org/vpm.json", "packages": [NAME]}
        for invalid in (None, {}, [{}], [dict(repo, packages=[])], [dict(repo, packages=NAME)],
                        [dict(repo, url="http://example.org")], [dict(repo, url=source()["url"])]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                make_listing(dict(source(), vpmRepos=invalid))
        fetch.assert_not_called()
        config = dict(source(), vpmRepos=[repo])
        valid = {"name": NAME, "version": "1.0.0", "url": ZIP}
        for invalid in (None, dict(valid, name="org.other"), dict(valid, version="2.0.0"),
                        dict(valid, url="file:///bad"), dict(valid, zipSHA256="bad")):
            fetch.return_value = json.dumps({"packages": {NAME: {"versions": {"1.0.0": invalid}}}})
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                make_listing(config)
        for raw in ('{"packages": {}}', '{"packages": {}, "packages": {}}',
                    json.dumps({"packages": {NAME: {"versions": {}}}})):
            fetch.return_value = raw
            with self.assertRaises(ValueError):
                make_listing(config)

    @patch("tools.vpm_index.download")
    def test_release_manifest_with_and_without_digest(self, fetch):
        standalone = ASSET.rsplit("/", 1)[0] + "/package.json"
        raw = json.dumps({"name": NAME, "version": "1.0.0", "url": ASSET})
        asset = {"name": "file.zip", "browser_download_url": ASSET, "state": "uploaded"}
        release = {"assets": [asset, dict(asset, name="package.json", browser_download_url=standalone)]}
        config = dict(source(), githubRepos=[{"repo": "example/tools", "packages": [NAME]}], stableOnly=True)
        for has_digest in (False, True):
            if has_digest:
                asset["digest"] = "sha256:" + hashlib.sha256(archive()).hexdigest()
            fetch.reset_mock()
            fetch.side_effect = [json.dumps([release]), raw.encode(), archive()]
            self.assertIn(NAME, make_listing(config)["packages"])
            self.assertEqual(fetch.call_count, 2 if has_digest else 3)
        fetch.side_effect = [json.dumps([release]), b"{}"]
        with self.assertRaisesRegex(ValueError, "Invalid package"):
            make_listing(config)
        config["githubRepos"][0]["packages"] = ["com.other"]
        fetch.side_effect = [json.dumps([release]), raw.encode()]
        with self.assertRaisesRegex(ValueError, "No VPM"):
            make_listing(config)

    @patch("tools.vpm_index.download")
    def test_stable_filter(self, fetch):
        payloads = {ZIP: archive("2.0.0-beta.1"), ASSET: archive()}
        fetch.side_effect = lambda url: payloads[url]
        index = make_listing(dict(source(ZIP, ASSET), stableOnly=True))
        self.assertEqual(list(index["packages"][NAME]["versions"]), ["1.0.0"])
        with self.assertRaisesRegex(ValueError, "boolean"):
            make_listing(dict(source(), stableOnly="true"))

    @patch("tools.vpm_index.download")
    def test_two_downloads_overlap_and_merge_in_input_order(self, fetch):
        links = [ZIP + str(i) for i in range(4)]
        second = Event()
        workers = set()

        def respond(url):
            workers.add(get_ident())
            i = links.index(url)
            if i == 0:
                self.assertTrue(second.wait(5))
            elif i == 1:
                second.set()
            return archive(f"1.0.{i}")

        fetch.side_effect = respond
        versions = make_listing(source(*links))["packages"][NAME]["versions"]
        self.assertEqual(len(workers), 2)
        self.assertEqual([m["url"] for m in versions.values()], links)

    @patch("tools.vpm_index.download")
    def test_rate_limit_pauses_other_downloads_and_retries(self, fetch):
        downloads = Downloads()
        clock = [100]
        calls = []

        def wait(seconds):
            # Simulate another worker arriving one second into the shared pause.
            calls.append(seconds)
            if len(calls) == 1:
                clock[0] += 1
                self.assertEqual(downloads.get(ASSET), b"other")
            else:
                clock[0] += seconds

        fetch.side_effect = [HTTPError(ZIP, 429, "limited", {"Retry-After": "3"}, BytesIO()), b"other", b"ok"]
        with patch("tools.vpm_index.time.monotonic", side_effect=lambda: clock[0]), \
                patch("tools.vpm_index.time.sleep", side_effect=wait):
            self.assertEqual(downloads.get(ZIP), b"ok")
        self.assertEqual(calls, [3, 2])

    @patch("tools.vpm_index.download")
    def test_retry_policy_respects_reset_and_caps_attempts(self, fetch):
        error = HTTPError(ZIP, 403, "limited", {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "123"}, BytesIO())
        self.addCleanup(error.close)
        with patch("tools.vpm_index.time.time", return_value=100):
            self.assertEqual(retry_delay(error, 0), 23)
        fetch.side_effect = HTTPError(ZIP, 403, "forbidden", {}, BytesIO())
        with self.assertRaises(HTTPError):
            Downloads().get(ZIP)
        self.assertEqual(fetch.call_count, 1)
        fetch.reset_mock()
        fetch.side_effect = HTTPError(ZIP, 429, "limited", {"Retry-After": "0"}, BytesIO())
        with self.assertRaises(HTTPError):
            Downloads().get(ZIP)
        self.assertEqual(fetch.call_count, 3)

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
        with self.assertRaisesRegex(ValueError, "Conflicting") as conflict:
            make_listing(source(ZIP, ASSET))
        self.assertIn(f"{NAME}@1.0.0: {ZIP} and {ASSET}", str(conflict.exception))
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
