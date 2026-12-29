"""Exercise GitHub publishing decisions without credentials or network access."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import publish
from tools.archives import write_unitypackage
from tools.build_package import build, checksums, digest
from test_build_package import create_package, PACKAGE, REPOSITORY, VERSION


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.prepare(VERSION)
        for attr in ("gh", "api"):
            mock = patch.object(publish, attr)
            setattr(self, attr, mock.start())
            self.addCleanup(mock.stop)

    def prepare(self, version):
        self.version = version
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        root = Path(workspace.name)
        create_package(root, version)
        self.destination = root / "assets"
        build(root, self.destination, REPOSITORY)
        self.checksum = digest(self.destination / "SHA256SUMS.txt")
        self.revision = "a" * 40
        self.commit = {"type": "commit", "sha": self.revision}
        self.assets = [
            {"name": file.name, "state": "uploaded", "size": file.stat().st_size, "digest": "sha256:" + digest(file)}
            for file in self.destination.iterdir()
        ]
        self.draft = {
            "id": 1, "draft": True, "tag_name": version, "prerelease": "-" in version, "assets": self.assets,
            "author": {"login": "github-actions[bot]"},
            "body": f"<!-- vpm-package-release: {REPOSITORY}@{self.revision} -->",
        }
        self.release = dict(self.draft, draft=False, body="### Added\n\n- 日本語 and 繁體中文.", html_url="published")

    def run_publish(self):
        return publish.publish(self.destination, REPOSITORY, self.version, self.revision, self.checksum)

    def verify_external(self, tag=None):
        return publish.validate_artifact(self.destination, REPOSITORY, self.revision, tag, check_listing=True)

    def refresh_checksums(self):
        files = [next(self.destination.glob(pattern)) for pattern in ("*.zip", "*.unitypackage", "package.json")]
        (self.destination / "SHA256SUMS.txt").write_bytes(checksums(files))

    def test_external_artifact_can_be_verified_without_publishing(self):
        self.assertEqual(self.verify_external(), self.checksum)
        self.assertEqual(self.verify_external(VERSION), self.checksum)
        self.gh.assert_not_called()
        self.api.assert_not_called()

    def test_external_artifact_must_match_tag_and_revision(self):
        with self.assertRaisesRegex(ValueError, "match the new tag"):
            self.verify_external("99.0.0")
        path = self.destination / "package.json"
        data = json.loads(path.read_bytes())
        data["sourceRevision"] = "b" * 40
        path.write_bytes(json.dumps(data).encode())
        self.refresh_checksums()
        with self.assertRaisesRegex(ValueError, "sourceRevision"):
            self.verify_external()

    def test_external_artifact_rejects_replaced_assets_before_release(self):
        self.checksum = self.verify_external()
        path = next(self.destination.glob("*.unitypackage"))
        path.write_bytes(b"replacement")
        with self.assertRaisesRegex(ValueError, "differ from the verified build"):
            self.verify_external()
        self.refresh_checksums()
        with self.assertRaisesRegex(ValueError, "Checksums differ"):
            self.run_publish()
        self.api.assert_not_called()
        self.gh.assert_not_called()

    def test_external_unitypackage_needs_complete_records_even_if_checksum_matches(self):
        path = next(self.destination.glob("*.unitypackage"))
        incomplete = self.destination.parent / "incomplete.unitypackage"
        write_unitypackage(incomplete, {"a" * 32 + "/pathname": b"Assets/Example"})
        path.write_bytes(incomplete.read_bytes())
        self.refresh_checksums()
        with self.assertRaisesRegex(ValueError, "asset.meta"):
            self.verify_external()

    def test_external_zip_checks_payload_crc_even_if_checksum_matches(self):
        path = next(self.destination.glob("*.zip"))
        with ZipFile(path, "a") as archive:
            archive.writestr("test.txt", b"known payload")
        path.write_bytes(path.read_bytes().replace(b"known payload", b"wrong payload"))
        self.refresh_checksums()
        with self.assertRaisesRegex(ValueError, "Corrupt ZIP entry"):
            self.verify_external()

    def test_tag_must_resolve_to_the_build_commit_before_creating_any_release(self):
        self.api.return_value = {"object": {"type": "commit", "sha": "b" * 40}}
        with self.assertRaisesRegex(ValueError, "Remote tag"):
            self.run_publish()
        self.gh.assert_not_called()

    def test_annotated_tag_and_new_draft_are_verified_before_publishing_changelog(self):
        tag = {"object": {"type": "tag", "sha": "c" * 40}}
        self.api.side_effect = [tag, {"object": self.commit}, [[]], [[dict(self.draft, assets=[])]],
                                self.draft, tag, {"object": self.commit}, self.release]
        self.assertEqual(self.run_publish(), "published")
        create, upload = self.gh.call_args_list
        self.assertEqual(create.args[:3], ("release", "create", VERSION))
        self.assertIn("--draft", create.args)
        self.assertNotIn("--prerelease", create.args)
        self.assertNotIn("--latest=false", create.args)
        self.assertIn(f"{PACKAGE} {VERSION}", create.args)
        self.assertEqual(upload.args[:3], ("release", "upload", VERSION))
        self.assertNotIn("--clobber", upload.args)
        self.assertEqual(self.api.call_args.kwargs["fields"], {"draft": False, "body": self.release["body"]})

    def test_prerelease_draft_publish_and_retry_leave_latest_alone(self):
        self.prepare("1.2.3-beta.1")
        self.assertEqual(self.verify_external(self.version), self.checksum)
        with self.assertRaisesRegex(ValueError, "match the new tag"):
            self.verify_external(VERSION)
        ref = {"object": self.commit}
        self.api.side_effect = [ref, [[]], [[dict(self.draft, assets=[])]], self.draft, ref, self.release]
        self.assertEqual(self.run_publish(), "published")
        create, upload = self.gh.call_args_list
        self.assertIn("--prerelease", create.args)
        self.assertIn("--latest=false", create.args)
        self.assertEqual(upload.args[:3], ("release", "upload", self.version))
        self.assertEqual(self.api.call_args.kwargs["fields"], {
            "draft": False, "body": self.release["body"], "prerelease": True, "make_latest": "false"})
        self.gh.reset_mock()
        self.api.side_effect = [ref, [[self.release]]]
        self.assertEqual(self.run_publish(), "published")
        self.gh.assert_not_called()

    def test_wrong_release_channel_stops_before_upload(self):
        for version in (VERSION, "1.2.3-rc.1"):
            self.prepare(version)
            wrong = dict(self.draft, prerelease=not self.draft["prerelease"], assets=[])
            self.api.side_effect = [{"object": self.commit}, [[wrong]]]
            with self.assertRaisesRegex(ValueError, "prerelease status"):
                self.run_publish()
        self.gh.assert_not_called()

    @patch("tools.publish.time.sleep")
    def test_delayed_draft_visibility_never_creates_a_second_draft(self, sleep):
        self.api.side_effect = [{"object": self.commit}, [[]], [[]], [[]], [[self.draft]],
                                self.draft, {"object": self.commit}, self.release]
        self.assertEqual(self.run_publish(), "published")
        self.assertEqual(sleep.call_count, 2)
        self.gh.assert_called_once()
        self.assertEqual(self.gh.call_args.args[:3], ("release", "create", VERSION))

    @patch("tools.publish.time.sleep")
    def test_invisible_draft_times_out_without_uploading(self, sleep):
        self.api.side_effect = [{"object": self.commit}] + [[[]]] * 7
        with self.assertRaisesRegex(ValueError, "verify the new release draft"):
            self.run_publish()
        self.assertEqual(sleep.call_count, 5)
        self.gh.assert_called_once()

    def test_idempotent_release_and_recoverable_draft(self):
        self.api.side_effect = [{"object": self.commit}, [[self.release]]]
        self.assertEqual(self.run_publish(), "published")
        self.gh.assert_not_called()
        partial = dict(self.draft, assets=self.assets[1:])
        self.api.side_effect = [{"object": self.commit}, [[partial]], self.draft,
                                {"object": self.commit}, self.release]
        self.assertEqual(self.run_publish(), "published")
        self.gh.assert_called_once_with("release", "upload", VERSION, "--repo", REPOSITORY,
                                        str(self.destination / self.assets[0]["name"]))

    def test_never_replaces_mismatched_or_unrelated_assets(self):
        for release in (dict(self.draft, body="Other draft"), dict(self.release, assets=[]),
                        dict(self.release, body="Manually edited release"),
                        dict(self.draft, assets=[dict(self.assets[0], digest="changed")])):
            self.api.side_effect = [{"object": self.commit}, [[release]]]
            with self.assertRaises(ValueError):
                self.run_publish()
        self.gh.assert_not_called()

    def test_modified_download_fails_before_any_api_request(self):
        next(self.destination.glob("*.unitypackage")).write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "differ"):
            self.run_publish()
        self.api.assert_not_called()
        self.gh.assert_not_called()
