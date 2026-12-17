"""Exercise GitHub publishing decisions without credentials or network access."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import publish
from tools.build_package import build, digest
from test_build_package import create_package, PACKAGE, REPOSITORY, VERSION


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        root = Path(workspace.name)
        create_package(root)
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
            "id": 1, "draft": True, "tag_name": VERSION, "prerelease": False, "assets": self.assets,
            "author": {"login": "github-actions[bot]"},
            "body": f"<!-- vpm-package-release: {REPOSITORY}@{self.revision} -->",
        }
        self.release = dict(self.draft, draft=False, body="### Added\n\n- 日本語 and 繁體中文.", html_url="published")
        for attr in ("gh", "api"):
            mock = patch.object(publish, attr)
            setattr(self, attr, mock.start())
            self.addCleanup(mock.stop)

    def run_publish(self):
        return publish.publish(self.destination, REPOSITORY, VERSION, self.revision, self.checksum)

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
        self.assertIn(f"{PACKAGE} {VERSION}", create.args)
        self.assertEqual(upload.args[:3], ("release", "upload", VERSION))
        self.assertNotIn("--clobber", upload.args)
        self.assertEqual(self.api.call_args.kwargs["fields"], {"draft": False, "body": self.release["body"]})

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
