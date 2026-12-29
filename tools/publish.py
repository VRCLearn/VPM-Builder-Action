"""Publish an already verified GitHub Actions artifact for a new package tag."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time
from zipfile import BadZipFile, ZipFile

if __package__:
    from .archives import verify_unitypackage
    from .vpm_index import check_listing_archive
    from .build_package import CHECKSUMS, PACKAGE_ID, REPOSITORY, checksums, digest, is_prerelease, release_notes, unique_keys
else:
    from archives import verify_unitypackage
    from vpm_index import check_listing_archive
    from build_package import CHECKSUMS, PACKAGE_ID, REPOSITORY, checksums, digest, is_prerelease, release_notes, unique_keys


def gh(*args, payload=None):
    result = subprocess.run(["gh", *args], input=payload, capture_output=True, check=True)
    return result.stdout.decode("utf-8")


def api(path, *args, fields=None):
    if fields is not None:
        data = json.dumps(fields).encode()
        return json.loads(gh("api", path, *args, "--input", "-", payload=data))
    return json.loads(gh("api", path, *args))


def tag_commit(repository, version, revision):
    target = api(f"repos/{repository}/git/ref/tags/{version}")["object"]
    if target["type"] == "tag":
        target = api(f"repos/{repository}/git/tags/{target['sha']}")["object"]
    if target["type"] != "commit" or target["sha"] != revision:
        raise ValueError("Remote tag no longer points to the checkout used to build the package")
    return target["sha"]


def find_release(repository, version):
    pages = api(f"repos/{repository}/releases?per_page=100", "--paginate", "--slurp")
    matches = [item for page in pages for item in page if item["tag_name"] == version]
    if len(matches) > 1:
        raise ValueError("Multiple releases have the same version tag")
    return matches[0] if matches else None


def missing_assets(release, version, inventory):
    if release["tag_name"] != version or release["prerelease"] != is_prerelease(version):
        raise ValueError("Unexpected tag or prerelease status")
    remaining = dict(inventory)
    for asset in release["assets"]:
        name = asset["name"]
        if asset["state"] != "uploaded" or remaining.pop(name, None) != (asset["digest"], asset["size"]):
            raise ValueError(f"Unexpected or modified remote asset: {name}")
    return sorted(remaining)


def load_assets(directory, repository, version, expected_checksums, *, revision=None, check_listing=False):
    if not REPOSITORY.fullmatch(repository):
        raise ValueError("Invalid repository")
    is_prerelease(version)
    files = {path.name: path for path in directory.iterdir()}
    if any(not f.is_file() or f.is_symlink() for f in files.values()) or len(files) != 4:
        raise ValueError("Expected exactly four regular release assets")
    if CHECKSUMS not in files or "package.json" not in files:
        raise ValueError("Missing SHA256SUMS.txt or package.json")
    if digest(files[CHECKSUMS]) != expected_checksums:
        raise ValueError("Checksums differ from the build job")
    raw = files["package.json"].read_bytes()
    manifest = json.loads(raw, object_pairs_hook=unique_keys)
    name = manifest.get("name") if isinstance(manifest, dict) else None
    if not isinstance(name, str) or not PACKAGE_ID.fullmatch(name) or manifest["version"] != version:
        raise ValueError("Manifest name or version does not match the release")
    if revision is not None and manifest.get("sourceRevision", revision) != revision:
        raise ValueError("Manifest sourceRevision differs from the workflow commit")
    stem = f"{name}-{version}"
    if set(files) != {CHECKSUMS, "package.json", stem + ".zip", stem + ".unitypackage"}:
        raise ValueError("Unexpected release asset names")
    archive = files[stem + ".zip"]
    expected = checksums([archive, files[stem + ".unitypackage"], files["package.json"]])
    if files[CHECKSUMS].read_bytes() != expected:
        raise ValueError("Downloaded assets differ from the verified build")
    if manifest["url"] != f"https://github.com/{repository}/releases/download/{version}/{stem}.zip":
        raise ValueError("Manifest points to a different release")
    verify_unitypackage(files[stem + ".unitypackage"])
    if check_listing:
        check_listing_archive(archive, manifest["url"])
    with ZipFile(archive) as package:
        names = package.namelist()
        if len(set(names)) != len(names) or not {"package.json", "CHANGELOG.md"} <= set(names):
            raise ValueError("Expected unique ZIP entries with package.json and CHANGELOG.md at the root")
        if package.testzip() is not None:
            raise ValueError("Corrupt ZIP entry")
        if package.read("package.json") != raw:
            raise ValueError("Standalone manifest differs from the ZIP")
        notes = release_notes(package.read("CHANGELOG.md"), version)
    inventory = {key: ("sha256:" + digest(path), path.stat().st_size) for key, path in files.items()}
    return name, notes, inventory


def publish(directory, repository, version, revision, expected_checksums):
    name, notes, inventory = load_assets(directory, repository, version, expected_checksums, revision=revision)
    commit = tag_commit(repository, version, revision)
    marker = f"<!-- vpm-package-release: {repository}@{commit} -->"
    release = find_release(repository, version)
    preview = is_prerelease(version)
    if release is None:
        flags = ("--prerelease", "--latest=false") if preview else ()
        gh("release", "create", version, "--repo", repository, "--verify-tag", "--target", commit,
           "--draft", "--title", f"{name} {version}", "--notes", marker, *flags)
        # GitHub can temporarily return the release list from before draft creation.
        # Retry only the read. Never create another draft on a delayed response.
        for delay in (0, 1, 2, 4, 8, 16):
            if delay:
                time.sleep(delay)
            release = find_release(repository, version)
            if release is not None:
                break
        if not release or not release["draft"]:
            raise ValueError("Could not verify the new release draft")
    missing = missing_assets(release, version, inventory)
    if release["draft"]:
        if release["author"]["login"] != "github-actions[bot]" or release["body"] != marker:
            raise ValueError("Refusing to edit another publisher's draft")
        if missing:
            gh("release", "upload", version, "--repo", repository, *(str(directory / file) for file in missing))
        endpoint = f"repos/{repository}/releases/{release['id']}"
        current = api(endpoint)
        if (not current["draft"] or current["body"] != marker
                or current["author"]["login"] != "github-actions[bot]" or missing_assets(current, version, inventory)):
            raise ValueError("Draft changed or is incomplete")
        tag_commit(repository, version, revision)
        fields = {"draft": False, "body": notes}
        if preview:
            fields.update(prerelease=True, make_latest="false")
        release = api(endpoint, "--method", "PATCH", fields=fields)
    if release["draft"] or missing_assets(release, version, inventory) or release["body"].strip() != notes:
        raise ValueError("Published release differs from the expected files or changelog")
    return release["html_url"]


def validate_artifact(directory, repository, revision, tag=None, check_listing=False):
    manifest = json.loads((directory / "package.json").read_bytes(), object_pairs_hook=unique_keys)
    if not isinstance(manifest, dict) or not isinstance(manifest.get("version"), str):
        raise ValueError("Expected a package.json object with a version string")
    version = manifest["version"]
    if tag is not None and tag != version:
        raise ValueError("Package version must match the new tag")
    checksum = digest(directory / CHECKSUMS)
    load_assets(directory, repository, version, checksum, revision=revision, check_listing=check_listing)
    return checksum


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only", action="store_true", help="Validate a supplied artifact without GitHub writes")
    parser.add_argument("--check-listing", action="store_true")
    args = parser.parse_args()
    env = os.environ
    directory = Path("release-assets")
    try:
        tag_push = env["GITHUB_EVENT_NAME"] == "push" and env["GITHUB_REF_TYPE"] == "tag"
        if args.verify_only:
            print(validate_artifact(directory, env["GITHUB_REPOSITORY"], env["BUILD_COMMIT"],
                                    env["GITHUB_REF_NAME"] if tag_push else None, args.check_listing))
        elif tag_push:
            print(publish(directory, env["GITHUB_REPOSITORY"], env["GITHUB_REF_NAME"],
                          env["BUILD_COMMIT"], env["CHECKSUM_DIGEST"]))
        else:
            sys.exit("Only a tag push can publish a release")
    except (KeyError, OSError, ValueError, EOFError, BadZipFile, tarfile.TarError, subprocess.CalledProcessError) as error:
        sys.exit(f"Release validation or upload failed: {error}")
