"""Build one embedded Unity package without running project code or starting Unity."""

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import tempfile
from uuid import NAMESPACE_URL, uuid5
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

if __package__:
    from .archives import verify_unitypackage, write_unitypackage
    from .build_vpm_site import semver_order
    from .readme_links import release_readme
    from .vpm_index import check_listing_archive
else:
    from archives import verify_unitypackage, write_unitypackage
    from build_vpm_site import semver_order
    from readme_links import release_readme
    from vpm_index import check_listing_archive


PACKAGE_ID = re.compile(r"[a-z0-9][a-z0-9_-]*(?:\.[a-z0-9][a-z0-9_-]*)+")
REPOSITORY = re.compile(r"[a-zA-Z0-9_-]+/(?!\.{1,2}$)[a-zA-Z0-9_.-]+")
GUID = re.compile(rb"^guid: ([0-9a-f]{32})\s*$", re.MULTILINE)
DOCUMENTS = ("README.md", "CHANGELOG.md", "LICENSE", "LICENSE.md", "LICENSE-MIT", "LICENSE-APACHE",
             "LICENSE-MIT.md", "LICENSE-APACHE.md", "NOTICE.md", "THIRD-PARTY-NOTICES.md", "LICENSING.md", "VR-SIMULATION.md")
CHECKSUMS = "SHA256SUMS.txt"


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate manifest key: {key}")
        result[key] = value
    return result


def package_directory(root, package=None):
    if package is not None:
        selected = Path(package)
        if selected.is_absolute() or ".." in selected.parts or (not selected.parts and package != "."):
            raise ValueError("Choose a package directory inside the repository")
        directory = root / selected
    else:
        manifests = (root / "Packages").glob("*/package.json")
        if (root / ".git").exists():
            # Include new package sources before staging, but skip ignored local dependencies.
            result = subprocess.run(
                ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                 "--", "Packages/*/package.json"],
                cwd=root, capture_output=True,
            )
            if result.returncode:
                raise ValueError("Cannot determine package candidates: " + result.stderr.decode(errors="replace").strip())
            visible = set(result.stdout.decode().split("\0"))
            manifests = (path for path in manifests if path.relative_to(root).as_posix() in visible)
        candidates = sorted(path.parent for path in manifests)
        if len(candidates) != 1:
            raise ValueError("Expected one embedded package under Packages/. Specify the package path explicitly.")
        directory, = candidates
    if directory.resolve() != directory or not (directory / "package.json").is_file():
        raise ValueError("Package must be a real directory with a package.json")
    return directory


def is_prerelease(version):
    # Published versions double as literal tag names, asset names and download URL segments.
    order = semver_order(version) if isinstance(version, str) and "+" not in version else None
    if order is None:
        raise ValueError("Invalid package version. Use X.Y.Z or X.Y.Z-prerelease without build metadata.")
    return not order[3]


def load_manifest(directory):
    path = directory / "package.json"
    if path.is_symlink():
        raise ValueError("Cannot use a linked manifest")
    manifest = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
    if not isinstance(manifest, dict):
        raise ValueError("Expected an object in package.json")
    if not isinstance(manifest.get("name"), str) or not PACKAGE_ID.fullmatch(manifest["name"]):
        raise ValueError("Invalid package name. Use a reverse-domain name.")
    is_prerelease(manifest.get("version"))
    author = manifest.get("author")
    if not isinstance(author, dict) or not all(
        isinstance(value, str) and value.strip()
        for value in (author.get("name"), author.get("email"), manifest.get("displayName"))
    ):
        raise ValueError("Define displayName, author.name and author.email in package.json")
    if "zipSHA256" in manifest:
        raise ValueError("zipSHA256 belongs in the index. Remove it from package.json.")
    return manifest


def release_notes(changelog, version):
    text = changelog.decode("utf-8-sig").replace("\r\n", "\n")
    entries = re.findall(
        r"^## \[" + re.escape(version) + r"\] - (\d{4}-\d{2}-\d{2})\n"
        r"(.*?)(?=^## |^\[[^\]\n]+\]: |\Z)", text, re.MULTILINE | re.DOTALL,
    )
    if len(entries) != 1 or not re.search(r"(?m)^(?!#)\S", entries[0][1]):
        raise ValueError(f"Expected one nonempty '## [{version}] - YYYY-MM-DD' section in CHANGELOG.md")
    date.fromisoformat(entries[0][0])
    return entries[0][1].strip()


def collect(root, directory):
    files, folders = {}, set()
    names = set()
    for entry in sorted(directory.rglob("*")):
        relative = entry.relative_to(directory)
        if any(part.startswith(".") or part == "node_modules" for part in relative.parts):
            continue
        if directory == root and relative.parts[0] in {"website", "source.json", "dist", "Assets", "Packages",
                                                        "ProjectSettings", "Library", "UserSettings", "Temp", "Logs"}:
            continue
        if any(part == "__pycache__" or part.endswith((".pyc", ".pyc.meta")) for part in relative.parts):
            continue
        path = relative.as_posix()
        if entry.is_symlink() or entry.resolve() != entry:
            raise ValueError(f"Cannot include a linked asset: {path}")
        if path.casefold() in names or any(re.search(r'[<>:"\\|?*\x00-\x1f]|[. ]$', part) for part in relative.parts):
            raise ValueError(f"Non-portable asset path: {path}")
        names.add(path.casefold())
        if entry.is_dir():
            folders.add(path)
        elif entry.is_file():
            files[path] = entry.read_bytes()
        else:
            raise ValueError(f"Expected a regular file: {path}")
    for name in DOCUMENTS:
        doc = root / name
        if doc.is_symlink():
            raise ValueError(f"Cannot include a linked document: {name}")
        if doc.is_file() and name not in files:
            if name.casefold() in names:
                raise ValueError(f"Conflicting document path: {name}")
            files[name] = doc.read_bytes()
            meta = root / (name + ".meta")
            if meta.is_symlink():
                raise ValueError(f"Cannot include linked metadata: {name}.meta")
            if meta.is_file():
                files[name + ".meta"] = meta.read_bytes()
    if "CHANGELOG.md" not in files:
        raise ValueError("Include CHANGELOG.md in the package or repository root")
    return files, folders


def generated_meta(package_id, path, *, folder=False):
    guid = uuid5(NAMESPACE_URL, f"vpm:{package_id}/{path}").hex
    importer = "DefaultImporter" if folder or not path.endswith(".md") else "TextScriptImporter"
    flags = "folderAsset: yes\n" if folder else ""
    return f"fileFormatVersion: 2\nguid: {guid}\n{flags}{importer}:\n  externalObjects: {{}}\n".encode()


def import_directory(manifest, unity_root):
    if unity_root is None:
        parts = [manifest["author"]["name"], manifest["displayName"]]
    else:
        prefix, *parts = unity_root.split("/")
        if prefix != "Assets" or not parts:
            raise ValueError("Expected a Unity import directory below Assets/")
    for part in parts:
        if (not part or part != part.strip() or part.startswith(".") or part.endswith((".", "~"))
                or not part.isprintable() or re.search(r'[<>:"/\\|?*]', part)
                or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", part.split(".")[0])):
            raise ValueError(f"Invalid folder below Assets/: {part!r}")
    return "/".join(["Assets", *parts])


def unity_records(package_id, files, folders, unity_root, root_guid=None):
    if root_guid is not None and not re.fullmatch("[0-9a-f]{32}", root_guid):
        raise ValueError("Expected a lowercase 32-digit Unity folder GUID")
    # Ignore Unity's hidden directories (e.g. Samples~) for manual import only.
    records = {}
    for path in sorted({"", *folders, *files}):
        if any(part.endswith("~") for part in PurePosixPath(path).parts):
            continue
        if path.endswith(".meta"):
            if path[:-5] not in folders and path[:-5] not in files:
                raise ValueError(f"Orphan metadata: {path}")
            continue
        folder = not path or path in folders
        meta = files.get(path + ".meta")
        if not path:
            meta = generated_meta(package_id, "", folder=True)
            if root_guid:
                meta = meta.replace(GUID.search(meta)[1], root_guid.encode("ascii"))
        elif meta is None:
            if path not in DOCUMENTS and path != "package.json":
                raise ValueError(f"Missing {path}.meta. Open the project in Unity and commit the metadata.")
            meta = generated_meta(package_id, path)
        guids = GUID.findall(meta)
        if len(guids) != 1:
            raise ValueError(f"Invalid GUID in {path}.meta")
        # Unity also imports directories whose metadata omits the type marker.
        markers = re.findall(rb"^folderAsset:[ \t]*(.*)$", meta.removeprefix(b"\xef\xbb\xbf"), re.MULTILINE)
        if markers and (len(markers) != 1 or markers[0].strip() != (b"yes" if folder else b"no")):
            raise ValueError(f"Invalid folderAsset for {path}.meta")
        guid = guids[0].decode("ascii")
        if guid in records:
            raise ValueError(f"Duplicate GUID for {path}: {guid}")
        pathname = unity_root + (f"/{path}" if path else "")
        records[guid] = None
        records[f"{guid}/pathname"] = pathname.encode()
        records[f"{guid}/asset.meta"] = meta
        if not folder:
            records[f"{guid}/asset"] = files[path]
    return records


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checksums(paths):
    return "".join(f"{digest(path)}  {path.name}\n" for path in paths).encode("ascii")


def build(root, output, repository, tag=None, package=None, *, check_listing=False, unity_root=None, root_guid=None, revision=None):
    root = root.resolve()
    directory = package_directory(root, package)
    if not REPOSITORY.fullmatch(repository):
        raise ValueError("Use owner/repository for the GitHub repository")
    if output.exists() or output.is_symlink() or output.resolve().is_relative_to(directory):
        raise ValueError("Choose a new output directory outside the embedded package")
    manifest = load_manifest(directory)
    name, version = manifest["name"], manifest["version"]
    if tag is not None and tag != version:
        raise ValueError(f"Tag {tag} does not match package version {version}")
    stem = f"{name}-{version}"
    uri = f"https://github.com/{repository}"
    if revision is not None:
        if not re.fullmatch("[0-9a-f]{40}", revision):
            raise ValueError("Provide the full source commit SHA")
        manifest["repository"] = {"type": "git", "url": uri + ".git", "revision": revision}
        manifest["sourceRevision"] = revision
    manifest["url"] = f"{uri}/releases/download/{version}/{stem}.zip"
    manifest.setdefault("documentationUrl", f"{uri}#readme")
    manifest.setdefault("changelogUrl", f"{uri}/releases/tag/{version}")
    files, folders = collect(root, directory)
    if "LICENSE" in files and (root / "LICENSE").is_file() and files["LICENSE"] == (root / "LICENSE").read_bytes():
        manifest.setdefault("licensesUrl", f"{uri}/blob/{version}/LICENSE")
    elif ((root / "README.md").is_file()
          and files.get("README.md") == (root / "README.md").read_bytes()
          and b"## License" in files["README.md"].splitlines()):
        manifest.setdefault("licensesUrl", f"{uri}/blob/{version}/README.md#license")
    if "README.md" in files:
        source = directory if (directory / "README.md").is_file() else root
        files["README.md"] = release_readme(files["README.md"], root, source, repository, version)
    release_notes(files["CHANGELOG.md"], version)
    files["package.json"] = (json.dumps(manifest, ensure_ascii=False, indent=4) + "\n").encode()
    records = unity_records(name, files, folders, import_directory(manifest, unity_root), root_guid)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".package-") as work:
        stage = Path(work) / "release"
        stage.mkdir()
        archive, manual, standalone = stage / f"{stem}.zip", stage / f"{stem}.unitypackage", stage / "package.json"
        with ZipFile(archive, "x") as target:
            for path, data in sorted(files.items()):
                entry = ZipInfo(path)
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                target.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(archive) as target:
            if target.namelist() != sorted(files) or any(target.read(path) != data for path, data in files.items()):
                raise ValueError("ZIP contents differ from the embedded package")
        if check_listing:
            check_listing_archive(archive, manifest["url"])
        write_unitypackage(manual, records)
        verify_unitypackage(manual, records)
        standalone.write_bytes(files["package.json"])
        (stage / CHECKSUMS).write_bytes(checksums([archive, manual, standalone]))
        stage.rename(output)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--package", help="Package directory relative to the repository root")
    parser.add_argument("--revision")
    parser.add_argument("--unity-root")
    parser.add_argument("--root-guid")
    parser.add_argument("--repository", required=True, help="GitHub owner/repository")
    parser.add_argument("--tag", help="Require the manifest version to match a new tag")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check-listing", action="store_true", help="Verify this ZIP can be indexed by the package site")
    args = parser.parse_args()
    try:
        result = build(args.root, args.output, args.repository, args.tag, args.package, check_listing=args.check_listing,
                       unity_root=args.unity_root, root_guid=args.root_guid, revision=args.revision)
    except (OSError, ValueError, BadZipFile, tarfile.TarError) as error:
        parser.exit(1, f"Package build failed: {error}\n")
    print(f"Verified {result['name']} {result['version']} in {args.output}")
