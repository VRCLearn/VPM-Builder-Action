"""Build and verify the VRCLearn VPM listing's three first-party examples."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import tarfile
import tempfile
from urllib.parse import urljoin, urlsplit
from uuid import NAMESPACE_URL, uuid5
from zipfile import BadZipFile, ZipFile, ZipInfo


if __package__:
    from .archives import verify_unitypackage, write_unitypackage
else:
    from archives import verify_unitypackage, write_unitypackage


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_URL = "https://github.com/VRCLearn/Template-VPM-Listing"
VERSION = "1.0.0"
STABLE_VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
CHECKSUMS = "SHA256SUMS.txt"
MANIFEST = "package.json"
SDK_RANGE = ">=3.10.4 <4.0.0"
EXAMPLES = (
    ("avatar", "Avatar", "virtual avatar projects", "com.vrchat.avatars"),
    ("world", "World", "world projects", "com.vrchat.worlds"),
    ("general", "General", "general Unity projects", None),
)


def encode_json(value):
    return (json.dumps(value, indent=4) + "\n").encode("utf-8")


def package_url(package_id, version):
    return f"{REPOSITORY_URL}/releases/download/{version}/{package_id}-{version}.zip"


def manifests():
    localized_descriptions = json.loads((ROOT / "examples/demo-package-localizations.json").read_bytes())
    for kind, title, projects, sdk in EXAMPLES:
        name = f"com.vrclearn.template-vpm-listing.{kind}-example"
        display_name = f"VRCLearn {title} Example"
        description = f"An empty VPM example for {projects}. Contains only package metadata."
        folder = f"Assets/VRCLearn/VPMListingExamples/{title}"
        guid = uuid5(NAMESPACE_URL, f"{REPOSITORY_URL}#{folder}").hex
        manifest = {
            "name": name,
            "displayName": display_name,
            "version": VERSION,
            "unity": "2022.3",
            "description": description,
            "localizations": {
                locale: {"displayName": display_name, "description": localized_description}
                for locale, localized_description in {"en-US": description, **localized_descriptions[kind]}.items()
            },
            "author": {"name": "VRCLearn", "email": "vpm@vrclearn.com", "url": "https://github.com/VRCLearn"},
            "keywords": ["vpm", "example", kind],
            "documentationUrl": f"{REPOSITORY_URL}#readme",
            "changelogUrl": f"{REPOSITORY_URL}/releases/tag/{VERSION}",
            "license": "MIT OR Apache-2.0",
            "licensesUrl": f"{REPOSITORY_URL}/blob/main/LICENSE",
            "url": package_url(name, VERSION),
            "legacyFolders": {folder: guid},
        }
        if sdk:
            manifest["vpmDependencies"] = {sdk: SDK_RANGE}
        yield manifest


def stem(manifest):
    return f"{manifest['name']}-{manifest['version']}"


def unity_records(manifest, package_bytes):
    (folder, folder_guid), = manifest["legacyFolders"].items()
    package_path = f"{folder}/{MANIFEST}"
    package_guid = uuid5(NAMESPACE_URL, f"{REPOSITORY_URL}#{package_path}").hex
    return {
        folder_guid: None,
        f"{folder_guid}/pathname": folder.encode("utf-8"),
        f"{folder_guid}/asset.meta": (
            f"fileFormatVersion: 2\nguid: {folder_guid}\nfolderAsset: yes\n"
            "DefaultImporter:\n  externalObjects: {}\n"
        ).encode("utf-8"),
        package_guid: None,
        f"{package_guid}/pathname": package_path.encode("utf-8"),
        f"{package_guid}/asset.meta": (
            f"fileFormatVersion: 2\nguid: {package_guid}\n"
            "PackageManifestImporter:\n  externalObjects: {}\n"
        ).encode("utf-8"),
        f"{package_guid}/asset": package_bytes,
    }


def expected_assets():
    return {
        stem(manifest) + suffix
        for manifest in manifests()
        for suffix in (".zip", ".unitypackage", ".package.json")
    }


def checksums(assets):
    return "".join(
        f"{sha256((assets / name).read_bytes()).hexdigest()}  {name}\n"
        for name in sorted(expected_assets())
    ).encode("ascii")


def build(assets):
    if assets.exists() or assets.is_symlink():
        raise ValueError("Choose a new release output directory")
    assets.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=assets.parent, prefix=".demo-release-") as temporary:
        staged = Path(temporary) / "assets"
        staged.mkdir()
        for manifest in manifests():
            base = stem(manifest)
            package_bytes = encode_json(manifest)
            (staged / f"{base}.package.json").write_bytes(package_bytes)
            with ZipFile(staged / f"{base}.zip", "x") as archive:
                archive.writestr(ZipInfo(MANIFEST), package_bytes)
            write_unitypackage(staged / f"{base}.unitypackage", unity_records(manifest, package_bytes))
        (staged / CHECKSUMS).write_bytes(checksums(staged))
        verify(staged)
        staged.rename(assets)


def verify(assets):
    files = list(assets.iterdir())
    if {file.name for file in files} != expected_assets() | {CHECKSUMS} or any(
        not file.is_file() or file.is_symlink() for file in files
    ):
        raise ValueError("Expected three VPM ZIPs, three UnityPackages, three manifests and SHA256SUMS.txt")
    if (assets / CHECKSUMS).read_bytes() != checksums(assets):
        raise ValueError("SHA256SUMS.txt must match all nine package attachments")
    for manifest in manifests():
        base = stem(manifest)
        package_bytes = (assets / f"{base}.package.json").read_bytes()
        if json.loads(package_bytes) != manifest:
            raise ValueError(f"The standalone manifest differs from the {base} example")
        with ZipFile(assets / f"{base}.zip") as archive:
            if archive.namelist() != [MANIFEST] or archive.read(MANIFEST) != package_bytes:
                raise ValueError(f"{base}.zip must contain only the matching root {MANIFEST}")
        verify_unitypackage(assets / f"{base}.unitypackage", unity_records(manifest, package_bytes))


def demo_config():
    config = json.loads((ROOT / "examples/source.json").read_bytes())
    config["infoLink"] = {"text": "Source and documentation", "url": REPOSITORY_URL}
    return config


def write_config(output, versions=(VERSION,), base_url=None):
    if not versions or any(not STABLE_VERSION.fullmatch(version) for version in versions):
        raise ValueError("Demo release versions must use stable, bare SemVer tags")
    config = demo_config()
    if base_url is not None:
        url = urlsplit(base_url)
        if (
            url.scheme not in {"http", "https"} or url.hostname not in {"127.0.0.1", "localhost", "::1"}
            or url.username is not None or url.query or url.fragment
        ):
            raise ValueError("Set a loopback HTTP(S) URL for the local preview")
        base_url = base_url.rstrip("/") + "/"
        config["url"] = urljoin(base_url, "index.json")
    config["packages"] = [
        {
            "name": manifest["name"],
            "releases": [
                urljoin(base_url, f"releases/{manifest['name']}-{version}.zip")
                if base_url else package_url(manifest["name"], version)
                for version in versions
            ],
        }
        for manifest in manifests()
    ]
    output.write_bytes(encode_json(config))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build").add_argument("--output", type=Path, required=True)
    commands.add_parser("verify").add_argument("--assets", type=Path, required=True)
    config = commands.add_parser("config")
    config.add_argument("--output", type=Path, required=True)
    config.add_argument("--version", dest="versions", action="append", help="demo version to include")
    config.add_argument("--base-url", help="loopback site root serving local attachments under releases/")
    args = parser.parse_args()
    try:
        if args.command == "build":
            build(args.output)
        elif args.command == "verify":
            verify(args.assets)
        else:
            write_config(args.output, args.versions or (VERSION,), args.base_url)
    except (OSError, ValueError, BadZipFile, tarfile.TarError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
