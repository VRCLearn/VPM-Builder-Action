import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from tools.build_package import build, package_directory, release_notes


PACKAGE = "org.example.tool"
REPOSITORY = "Alice/MyTool"
VERSION = "1.2.3"
STEM = f"{PACKAGE}-{VERSION}"
SCRIPT_GUID = "a" * 32
CHANGELOG = """# Changelog

## [Unreleased]

### Changed

- Upcoming change.

## [1.2.3] - 2026-12-17

### Added

- 日本語 and 繁體中文.

## [1.0.0] - 2026-01-02

- Initial release.

[1.2.3]: https://example.org
"""


def create_package(root, version=VERSION):
    folder = root / "Packages" / PACKAGE
    (folder / "Editor").mkdir(parents=True)
    (folder / "package.json").write_text(json.dumps({
        "name": PACKAGE, "version": version, "displayName": "My Tool",
        "author": {"name": "Alice", "email": "dev@example.org"},
        "vpmDependencies": {"com.vrchat.avatars": ">=3.8.0"},
        "url": "https://example.org/obsolete.zip",
    }), encoding="utf-8")
    (root / "CHANGELOG.md").write_text(CHANGELOG.replace(VERSION, version), encoding="utf-8")
    (root / "LICENSE").write_text("Test license", encoding="utf-8")
    (root / "README.md").write_text("Project", encoding="utf-8")
    (folder / "Editor.meta").write_text(f"guid: {'b'*32}\nfolderAsset: yes\n", encoding="utf-8")
    (folder / "Editor/Tool.cs").write_bytes(b"// Tool\n")
    (folder / "Editor/Tool.cs.meta").write_text(f"guid: {SCRIPT_GUID}\n", encoding="utf-8")
    return folder


class BuildTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.folder = create_package(self.root)
        self.output = self.root / "dist/release"

    def test_dual_license_links_to_tagged_readme(self):
        (self.root / "LICENSE").unlink()
        (self.root / "LICENSE-MIT").write_text("MIT", encoding="utf-8")
        (self.root / "LICENSE-APACHE").write_text("Apache", encoding="utf-8")
        (self.root / "README.md").write_text("## License\nMIT OR Apache-2.0", encoding="utf-8")
        build(self.root, self.output, REPOSITORY, VERSION)
        manifest = json.loads((self.output / "package.json").read_bytes())
        self.assertEqual(manifest["licensesUrl"], f"https://github.com/{REPOSITORY}/blob/{VERSION}/README.md#license")

    def test_release_readme_uses_versioned_links_in_both_archives(self):
        source = self.root / "README.md"
        readme = (
            '[guide](./docs/guide.md?view=full#setup "Guide")\n'
            '[package](Packages/)\n'
            '<a href="docs/README.ja-JP.md"><img src="docs/banner.svg"></a>\n'
            '![preview](<docs/my image.png>)\n'
            '[![badge](docs/button.svg)](guide.md)\n'
            '![preview][image]\n[image]: docs/icon.png\n'
            '[license][terms]\n[terms]: LICENSE\n'
        )
        unchanged = (
            '[local](#install) [site](https://example.org/) [mail](mailto:test@example.org)\n'
            '`[code](demo)`\n```md\n[example](guide.md)\n```\n'
        )
        source.write_text(readme + unchanged, encoding="utf-8", newline="\n")
        build(self.root, self.output, REPOSITORY, VERSION)
        base = f"https://github.com/{REPOSITORY}"
        raw = f"https://raw.githubusercontent.com/{REPOSITORY}/{VERSION}"
        blob = f"{base}/blob/{VERSION}"
        expected = (
            f'[guide]({blob}/docs/guide.md?view=full#setup "Guide")\n'
            f'[package]({base}/tree/{VERSION}/Packages)\n'
            f'<a href="{blob}/docs/README.ja-JP.md"><img src="{raw}/docs/banner.svg"></a>\n'
            f'![preview](<{raw}/docs/my%20image.png>)\n'
            f'[![badge]({raw}/docs/button.svg)]({blob}/guide.md)\n'
            f'![preview][image]\n[image]: {raw}/docs/icon.png\n'
            f'[license][terms]\n[terms]: {blob}/LICENSE\n'
        ).encode() + unchanged.encode()
        self.assertEqual(source.read_bytes(), (readme + unchanged).encode())
        with ZipFile(self.output / (STEM + ".zip")) as archive:
            self.assertEqual(archive.read("README.md"), expected)
        with tarfile.open(self.output / (STEM + ".unitypackage")) as archive:
            record = next(item.name.split("/")[0] for item in archive
                          if item.name.endswith("/pathname") and archive.extractfile(item).read().endswith(b"/README.md"))
            self.assertEqual(archive.extractfile(f"{record}/asset").read(), expected)

    def test_package_readme_resolves_from_embedded_directory(self):
        (self.folder / "README.md").write_text("[file](Editor/Tool.cs)", encoding="utf-8")
        build(self.root, self.output, REPOSITORY)
        path = self.folder.relative_to(self.root).as_posix()
        with ZipFile(self.output / (STEM + ".zip")) as archive:
            self.assertEqual(archive.read("README.md").decode(),
                             f"[file](https://github.com/{REPOSITORY}/blob/{VERSION}/{path}/Editor/Tool.cs)")

    def test_two_formats_are_reproducible_and_preserve_source_assets(self):
        initial = (self.folder / "package.json").read_bytes()
        (self.folder / ".secret").write_bytes(b"not part of the package")
        (self.folder / "Samples~").mkdir()
        (self.folder / "Samples~/readme.md").write_bytes(b"sample")
        build(self.root, self.output, REPOSITORY, VERSION)
        other = self.root / "new"
        build(self.root, other, REPOSITORY)
        self.assertEqual((self.folder / "package.json").read_bytes(), initial)
        self.assertEqual({p.name for p in self.output.iterdir()}, {
            STEM + ".unitypackage", STEM + ".zip", "package.json", "SHA256SUMS.txt",
        })
        for file in self.output.iterdir():
            self.assertEqual(file.read_bytes(), (other / file.name).read_bytes())
        sums = (self.output / "SHA256SUMS.txt").read_text(encoding="ascii").splitlines()
        self.assertEqual(len(sums), 3)
        for line in sums:
            digest, name = line.split("  ")
            self.assertEqual(digest, hashlib.sha256((self.output / name).read_bytes()).hexdigest())
        manifest = (self.output / "package.json").read_bytes()
        self.assertEqual(json.loads(manifest)["url"], f"https://github.com/{REPOSITORY}/releases/download/{VERSION}/{STEM}.zip")
        self.assertNotIn("zipSHA256", json.loads(manifest))
        with ZipFile(self.output / (STEM + ".zip")) as archive:
            self.assertEqual(archive.read("package.json"), manifest)
            self.assertNotIn(".secret", archive.namelist())
            self.assertIn("Samples~/readme.md", archive.namelist())
            self.assertEqual(archive.read("Editor/Tool.cs.meta"), (self.folder / "Editor/Tool.cs.meta").read_bytes())
            self.assertEqual(archive.read("LICENSE"), b"Test license")
        manual = self.output / (STEM + ".unitypackage")
        self.assertEqual(manual.read_bytes()[10:23], b"archtemp.tar\x00")
        with tarfile.open(manual, "r:gz") as archive:
            paths = {archive.extractfile(item).read().decode(): item.name.split("/")[0]
                     for item in archive if item.name.endswith("/pathname")}
            self.assertEqual(paths["Assets/Alice/My Tool/Editor/Tool.cs"], SCRIPT_GUID)
            self.assertFalse(any("Samples~" in path for path in paths))
            self.assertIn("Assets/Alice/My Tool/LICENSE", paths)
            guid = paths["Assets/Alice/My Tool/package.json"]
            self.assertEqual(archive.extractfile(f"{guid}/asset").read(), manifest)

    def test_directory_marker_is_optional_and_metadata_is_preserved(self):
        (self.folder / "Empty").mkdir()
        for name, digit in (("Editor", "b"), ("Empty", "c")):
            (self.folder / (name + ".meta")).write_bytes(
                b"\xef\xbb\xbffileFormatVersion: 2\r\nguid: " + digit.encode() * 32 + b"\r\n")
        build(self.root, self.output, REPOSITORY)
        with ZipFile(self.output / (STEM + ".zip")) as package, \
                tarfile.open(self.output / (STEM + ".unitypackage")) as manual:
            for name, digit in (("Editor", "b"), ("Empty", "c")):
                meta = (self.folder / (name + ".meta")).read_bytes()
                self.assertEqual(package.read(name + ".meta"), meta)
                self.assertEqual(manual.extractfile(digit * 32 + "/asset.meta").read(), meta)
                self.assertNotIn(digit * 32 + "/asset", manual.getnames())

    def test_explicit_folder_marker_must_match_disk(self):
        for value in ("no", "unknown", "yes\nfolderAsset: no"):
            with self.subTest(value=value):
                (self.folder / "Editor.meta").write_text(f"guid: {'b'*32}\nfolderAsset: {value}\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "folderAsset"):
                    build(self.root, self.output, REPOSITORY)

    def test_explicit_root_package_excludes_website_and_project_files(self):
        for file in self.folder.iterdir():
            file.rename(self.root / file.name)
        (self.root / "source.json").write_bytes(b"{}")
        (self.root / "website").mkdir()
        (self.root / "website/banner.png").write_bytes(b"image")
        output = self.root.parent / (self.root.name + "-artifact")
        import shutil
        self.addCleanup(shutil.rmtree, output, ignore_errors=True)
        build(self.root, output, REPOSITORY, package=".")
        with ZipFile(output / f"{STEM}.zip") as archive:
            self.assertIn("Editor/Tool.cs", archive.namelist())
            self.assertNotIn("source.json", archive.namelist())
            self.assertNotIn("website/banner.png", archive.namelist())

    def test_repository_revision_and_notice_metadata(self):
        (self.root / "NOTICE.md").write_bytes(b"notice")
        meta = b"guid: " + b"e" * 32 + b"\n"
        (self.root / "NOTICE.md.meta").write_bytes(meta)
        result = build(self.root, self.output, REPOSITORY, revision="f" * 40)
        self.assertEqual(result["sourceRevision"], result["repository"]["revision"])
        with ZipFile(self.output / f"{STEM}.zip") as archive:
            self.assertEqual(archive.read("NOTICE.md.meta"), meta)

    def test_import_names_are_individual_folder_names(self):
        path = self.folder / "package.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        for field, key in ((manifest["author"], "name"), (manifest, "displayName")):
            original = field[key]
            for invalid in ("../Other", "A/B", "A\\B", "A:Tool", "CON", "Tool.", "Tool ", ".hidden", "A\nB"):
                with self.subTest(key=key, value=invalid), self.assertRaisesRegex(ValueError, "Assets"):
                    field[key] = invalid
                    path.write_text(json.dumps(manifest), encoding="utf-8")
                    build(self.root, self.output, REPOSITORY)
            field[key] = original
        manifest["author"]["name"] = "测试 Team"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        build(self.root, self.output, REPOSITORY)
        with tarfile.open(self.output / f"{STEM}.unitypackage") as archive:
            paths = [archive.extractfile(item).read().decode() for item in archive if item.name.endswith("/pathname")]
            self.assertIn("Assets/测试 Team/My Tool/package.json", paths)

    def test_manual_import_identity(self):
        with self.assertRaisesRegex(ValueError, "Assets"):
            build(self.root, self.output, REPOSITORY, unity_root="Assets/../Tool")
        build(self.root, self.output, REPOSITORY, unity_root="Assets/Alice/Custom Tool", root_guid="c" * 32)
        with tarfile.open(self.output / f"{STEM}.unitypackage") as archive:
            self.assertEqual(archive.extractfile("c" * 32 + "/pathname").read(), b"Assets/Alice/Custom Tool")

    def test_changelog_exact_section(self):
        for text in (CHANGELOG, CHANGELOG.replace("\n", "\r\n")):
            self.assertEqual(release_notes(text.encode(), VERSION), "### Added\n\n- 日本語 and 繁體中文.")
        for invalid in (CHANGELOG * 2, CHANGELOG.replace("1.2.3", "1.2.30"),
                        CHANGELOG.replace("12-17", "02-30"), CHANGELOG.replace("- 日本語 and 繁體中文.", "")):
            with self.assertRaises(ValueError):
                release_notes(invalid.encode(), VERSION)

    def test_prerelease_assets_and_changelog_use_the_exact_tag(self):
        for version in ("0.1.0-alpha", "1.2.3-beta.1", "1.2.3-rc.0", "2.0.0-01a.test-build.15"):
            with self.subTest(version=version):
                root = self.root / version
                create_package(root, version)
                output = root / "dist"
                result = build(root, output, REPOSITORY, version, check_listing=True)
                stem = f"{PACKAGE}-{version}"
                self.assertTrue(result["url"].endswith(f"/{version}/{stem}.zip"))
                self.assertTrue((output / f"{stem}.unitypackage").is_file())
                with ZipFile(output / f"{stem}.zip") as archive:
                    self.assertEqual(json.loads(archive.read("package.json"))["version"], version)
                    self.assertIn("日本語", release_notes(archive.read("CHANGELOG.md"), version))

    def test_invalid_package_versions_stop_before_writing(self):
        path = self.folder / "package.json"
        manifest = json.loads(path.read_bytes())
        for version in (None, 1, "v1.2.3", "1.02.3", "1.2.3-", "1.2.3-.rc", "1.2.3-rc.",
                        "1.2.3-alpha..1", "1.2.3-rc.01", "1.2.3-β", "1.2.3-rc_1", "1.2.3-beta+build"):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "Invalid package version"):
                path.write_text(json.dumps(dict(manifest, version=version)), encoding="utf-8")
                build(self.root, self.output, REPOSITORY)
        self.assertFalse(self.output.exists())

    def test_tag_and_output_guards(self):
        for tag in ("1.2.4", "v1.2.3", "1.2.3-beta"):
            with self.assertRaisesRegex(ValueError, "Tag"):
                build(self.root, self.output, REPOSITORY, tag)
        with self.assertRaises(ValueError):
            build(self.root, self.folder / "dist", REPOSITORY)
        with self.assertRaises(ValueError):
            build(self.root, self.output, "../example")
        self.assertFalse(self.output.exists())
        self.output.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "new output"):
            build(self.root, self.output, REPOSITORY)

    def test_invalid_manifest_or_metadata_never_leaves_partial_release(self):
        meta = self.folder / "Editor/Tool.cs.meta"
        for value, reason in ((f"guid: {'b' * 32}", "GUID"), ("guid: invalid", "GUID"),
                              (f"guid: {SCRIPT_GUID}\nfolderAsset: yes", "folderAsset")):
            meta.write_text(value, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, reason):
                build(self.root, self.output, REPOSITORY)
        meta.unlink()
        with self.assertRaisesRegex(ValueError, "Missing Editor/Tool.cs.meta"):
            build(self.root, self.output, REPOSITORY)
        (self.folder / "package.json").write_text('{"name":"one","name":"two"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            build(self.root, self.output, REPOSITORY)
        self.assertFalse(self.output.exists())

    def test_auto_selection_respects_git_ignored_packages(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        packages = self.root / "Packages"
        ignore = packages / ".gitignore"
        ignore.write_text(f"/*/\n!/{PACKAGE}/\n", encoding="utf-8")
        other = packages / "org.example.dependency"
        other.mkdir()
        (other / "package.json").write_text("{}", encoding="utf-8")
        self.assertEqual(package_directory(self.root), self.folder)
        self.assertEqual(package_directory(self.root, "Packages/org.example.dependency"), other)
        ignore.write_text("/*/\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Expected one"):
            package_directory(self.root)
        subprocess.run(["git", "add", "-f", "--", f"Packages/{PACKAGE}/package.json"],
                       cwd=self.root, check=True)
        self.assertEqual(package_directory(self.root), self.folder)
        ignore.write_text("", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Expected one"):
            package_directory(self.root)

    def test_package_selection_is_explicit_if_ambiguous(self):
        extra = self.root / "Packages/org.example.second"
        extra.mkdir()
        (extra / "package.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Expected one"):
            build(self.root, self.output, REPOSITORY)
        for path in (".", "../bad", str(self.folder)):
            with self.assertRaises(ValueError):
                package_directory(self.root, path)
        build(self.root, self.output, REPOSITORY, package=f"Packages/{PACKAGE}")
        self.assertTrue((self.output / "package.json").exists())
