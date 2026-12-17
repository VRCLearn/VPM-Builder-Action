"""Publish an already verified GitHub Actions artifact for a new stable tag."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time
from zipfile import ZipFile

if __package__:
    from .build_package import CHECKSUMS, PACKAGE_ID, REPOSITORY, STABLE, checksums, digest, release_notes, unique_keys
else:
    from build_package import CHECKSUMS, PACKAGE_ID, REPOSITORY, STABLE, checksums, digest, release_notes, unique_keys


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
    if release["tag_name"] != version or release["prerelease"]:
        raise ValueError("Unexpected tag or prerelease")
    remaining = dict(inventory)
    for asset in release["assets"]:
        name = asset["name"]
        if asset["state"] != "uploaded" or remaining.pop(name, None) != (asset["digest"], asset["size"]):
            raise ValueError(f"Unexpected or modified remote asset: {name}")
    return sorted(remaining)


def load_assets(directory, repository, version, expected_checksums):
    if not REPOSITORY.fullmatch(repository) or not STABLE.fullmatch(version):
        raise ValueError("Invalid repository or stable tag")
    files = {path.name: path for path in directory.iterdir()}
    if any(not f.is_file() or f.is_symlink() for f in files.values()) or len(files) != 4:
        raise ValueError("Expected exactly four regular release assets")
    if digest(files[CHECKSUMS]) != expected_checksums:
        raise ValueError("Checksums differ from the build job")
    raw = files["package.json"].read_bytes()
    manifest = json.loads(raw, object_pairs_hook=unique_keys)
    name = manifest["name"]
    if not PACKAGE_ID.fullmatch(name) or manifest["version"] != version:
        raise ValueError("Manifest name or version does not match the release")
    stem = f"{name}-{version}"
    archive = files[stem + ".zip"]
    expected = checksums([archive, files[stem + ".unitypackage"], files["package.json"]])
    if files[CHECKSUMS].read_bytes() != expected:
        raise ValueError("Downloaded assets differ from the verified build")
    if manifest["url"] != f"https://github.com/{repository}/releases/download/{version}/{stem}.zip":
        raise ValueError("Manifest points to a different release")
    with ZipFile(archive) as package:
        if package.read("package.json") != raw:
            raise ValueError("Standalone manifest differs from the ZIP")
        notes = release_notes(package.read("CHANGELOG.md"), version)
    inventory = {key: ("sha256:" + digest(path), path.stat().st_size) for key, path in files.items()}
    return name, notes, inventory


def publish(directory, repository, version, revision, expected_checksums):
    name, notes, inventory = load_assets(directory, repository, version, expected_checksums)
    commit = tag_commit(repository, version, revision)
    marker = f"<!-- vpm-package-release: {repository}@{commit} -->"
    release = find_release(repository, version)
    if release is None:
        gh("release", "create", version, "--repo", repository, "--verify-tag", "--target", commit,
           "--draft", "--title", f"{name} {version}", "--notes", marker)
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
        release = api(endpoint, "--method", "PATCH", fields={"draft": False, "body": notes})
    if release["draft"] or missing_assets(release, version, inventory) or release["body"].strip() != notes:
        raise ValueError("Published release differs from the expected files or changelog")
    return release["html_url"]


if __name__ == "__main__":
    env = os.environ
    if env["GITHUB_EVENT_NAME"] != "push" or env["GITHUB_REF_TYPE"] != "tag":
        sys.exit("Only a tag push can publish a release")
    try:
        print(publish(Path("release-assets"), env["GITHUB_REPOSITORY"], env["GITHUB_REF_NAME"],
                      env["BUILD_COMMIT"], env["CHECKSUM_DIGEST"]))
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Release validation or upload failed: {error}")
