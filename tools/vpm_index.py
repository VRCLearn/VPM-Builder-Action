"""Build a VPM repository from public ZIP assets and VPM indexes."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
import hashlib
import io
import json
import os
import re
from threading import Lock
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

if __package__:
    from .build_vpm_site import reserve_package_path, reserved_site_paths, semver_order
    from .localize_vpm_index import JsonObject, PACKAGE_FIELDS, listing_metadata, require_object, validate_localizations
else:
    from build_vpm_site import reserve_package_path, reserved_site_paths, semver_order
    from localize_vpm_index import JsonObject, PACKAGE_FIELDS, listing_metadata, require_object, validate_localizations


REPOSITORY = re.compile(r"[A-Za-z0-9_-]+/(?!\.{1,2}$)[A-Za-z0-9_.-]+")
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024


def https_url(value):
    if isinstance(value, str):
        url = urllib.parse.urlsplit(value)
        if url.scheme == "https" and url.hostname and url.username is None and not url.fragment:
            return value
    raise ValueError("Expected an HTTPS URL without credentials or fragment")


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        https_url(new_url)
        return super().redirect_request(request, response, code, message, headers, new_url)


def download(url, *, api=False, limit=MAX_ARCHIVE_BYTES):
    request = urllib.request.Request(https_url(url), headers={"User-Agent": "VRCLearn-VPM-Listing"})
    if api:
        if urllib.parse.urlsplit(url).netloc != "api.github.com":
            raise ValueError("Unexpected GitHub API host")
        if token := os.environ.get("GITHUB_TOKEN"):
            request.add_unredirected_header("Authorization", "Bearer " + token)
    with urllib.request.build_opener(SafeRedirect()).open(request, timeout=60) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Response exceeds {limit} bytes for {url}")
    return data


def github_asset_url(asset, repository):
    link = https_url(asset["browser_download_url"])
    if not link.lower().startswith(f"https://github.com/{repository.lower()}/releases/download/"):
        raise ValueError(f"Unexpected asset URL for {repository}")
    return link


def retry_delay(error, attempt):
    headers = error.headers or {}
    wait = headers.get("Retry-After")
    exhausted = headers.get("X-RateLimit-Remaining") == "0"
    if error.code != 429 and not (error.code == 403 and (wait or exhausted)):
        return None
    if wait:
        if wait.isdecimal():
            return int(wait)
        try:
            return max(0, parsedate_to_datetime(wait).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError):
            pass
    reset = headers.get("X-RateLimit-Reset", "")
    if exhausted and reset.isdecimal():
        return max(0, int(reset) - time.time())
    return 60 * 2 ** attempt


class Downloads:
    """Share one rate-limit deadline between this build's two download workers."""

    def __init__(self):
        self.lock = Lock()
        self.resume_at = 0

    def get(self, url, **options):
        for attempt in range(3):
            while True:
                with self.lock:
                    remaining = self.resume_at - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(remaining)
            try:
                return download(url, **options)
            except urllib.error.HTTPError as error:
                delay = retry_delay(error, attempt)
                error.close()
                if delay is None or attempt == 2:
                    raise
                if delay > 300:
                    raise ValueError(f"Rate limited by {urllib.parse.urlsplit(url).hostname}. "
                                     f"Retry after {delay:.0f} seconds.") from error
                with self.lock:
                    self.resume_at = max(self.resume_at, time.monotonic() + delay)


def ordered_map(function, items):
    """Bound in-flight work even on Python 3.11, where Executor.map submits every item."""
    if len(items) < 2:
        yield from map(function, items)
        return
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = deque()
        for item in items:
            if len(pending) == 2:
                yield pending.popleft().result()
            pending.append(pool.submit(function, item))
        for future in pending:
            yield future.result()


def release_archives(release, repository, downloads):
    uploaded = [asset for asset in release["assets"] if asset.get("state") == "uploaded"]
    archives = {github_asset_url(a, repository): a for a in uploaded if a["name"].lower().endswith(".zip")}
    for asset in uploaded:
        if asset["name"] != "package.json":
            continue
        url = github_asset_url(asset, repository)
        raw = downloads.get(url, limit=1024 * 1024)
        check_asset(raw, asset, url)
        manifest = require_object(json.loads(raw, object_pairs_hook=unique_object), url)
        validate_identity(manifest, url)
        link = https_url(manifest.get("url"))
        if link not in archives:
            raise ValueError(f"{url} must point to a ZIP in the same release")
        archives[link] = dict(archives[link], manifest=manifest)
    return archives.items()


def release_assets(repository, stable_only, downloads):
    if not isinstance(repository, str) or not REPOSITORY.fullmatch(repository):
        raise ValueError("Expected a GitHub owner/repository")
    assets = []
    published = False
    page = 1
    while True:
        url = f"https://api.github.com/repos/{repository}/releases?per_page=100&page={page}"
        releases = json.loads(downloads.get(url, api=True, limit=16 * 1024 * 1024))
        if not isinstance(releases, list):
            raise ValueError(f"Expected a release list for {repository}")
        selected = [release for release in releases
                    if not release.get("draft") and not (stable_only and release.get("prerelease"))]
        if selected:
            published = True
            for group in ordered_map(lambda r: release_archives(r, repository, downloads), selected):
                assets.extend(group)
        if len(releases) < 100:
            return assets if published else None
        page += 1


def check_asset(data, asset, url):
    digest = hashlib.sha256(data).hexdigest()
    if asset:
        if asset.get("size") is not None and asset["size"] != len(data):
            raise ValueError(f"ZIP size mismatch for {url}")
        if asset.get("digest") and asset["digest"] != "sha256:" + digest:
            raise ValueError(f"ZIP SHA-256 mismatch for {url}")
    return digest


def manifest_from_zip(data, url, asset=None):
    digest = check_asset(data, asset, url)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = [entry for entry in archive.infolist() if entry.filename == "package.json"]
            if not entries and asset is not None:
                return None  # A release may include unrelated archives.
            if len(entries) != 1 or entries[0].file_size > 1024 * 1024:
                raise ValueError(f"Expected one root package.json up to 1 MiB in {url}")
            manifest = require_object(json.loads(archive.read(entries[0]), object_pairs_hook=JsonObject), url)
    except (zipfile.BadZipFile, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Invalid ZIP or package.json at {url}: {error}") from error
    return finalize_manifest(manifest, url, digest)


def finalize_manifest(manifest, url, digest):
    name, version = validate_identity(manifest, url)
    if not validate_localizations(manifest, f"package.json ({name}@{version})", PACKAGE_FIELDS):
        manifest.pop("localizations", None)
    manifest.update(url=url, zipSHA256=digest)
    return manifest


def validate_identity(manifest, url):
    name, version = manifest.get("name"), manifest.get("version")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*", name):
        raise ValueError(f"Invalid package name in {url}")
    if not isinstance(version, str) or semver_order(version) is None:
        raise ValueError(f"Invalid version for {name} in {url}")
    return name, version


def merge_version(index, manifest):
    name, version = manifest["name"], manifest["version"]
    versions = index["packages"].setdefault(name, {"versions": {}})["versions"]
    if version in versions and versions[version] != manifest:
        raise ValueError(f"Conflicting manifests for {name}@{version}: "
                         f"{versions[version]['url']} and {manifest['url']}")
    versions[version] = manifest


def unique_object(pairs):
    obj = JsonObject(pairs)
    if obj.duplicates:
        raise ValueError(f"Duplicate VPM index key: {obj.duplicates[0]}")
    return obj


def import_repository(index, repository, downloads):
    url = https_url(require_object(repository, "vpmRepos entry").get("url"))
    selected = repository.get("packages")
    if not isinstance(selected, list) or not selected or not all(isinstance(k, str) and k for k in selected):
        raise ValueError("Each vpmRepos entry requires a nonempty packages array of package IDs")
    if url == index["url"]:
        raise ValueError("A catalog cannot import itself")
    data = json.loads(downloads.get(url, limit=16 * 1024 * 1024), object_pairs_hook=unique_object)
    packages = require_object(require_object(data, url).get("packages"), f"{url}.packages")
    for name in dict.fromkeys(selected):
        package = require_object(packages.get(name), f"{url} package {name}")
        versions = require_object(package.get("versions"), f"{name}.versions")
        if not versions:
            raise ValueError(f"No versions for {name} in {url}")
        for version, manifest in versions.items():
            label = f"{name}@{version} in {url}"
            require_object(manifest, label)
            if validate_identity(manifest, url) != (name, version):
                raise ValueError(f"Manifest does not match {label}")
            https_url(manifest.get("url"))
            digest = manifest.get("zipSHA256")
            if "zipSHA256" in manifest and (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest)):
                raise ValueError(f"Invalid zipSHA256 for {label}")
            merge_version(index, manifest)


def check_listing_archive(archive, url):
    """Check the finished ZIP before publishing a package with its own site."""
    if archive.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError(f"{archive.name} exceeds the listing limit of {MAX_ARCHIVE_BYTES} bytes")
    manifest = manifest_from_zip(archive.read_bytes(), url)
    if not isinstance(manifest.get("description", ""), str):
        raise ValueError("package.json.description must be a string")
    reserve_package_path(manifest["name"], reserved_site_paths())


def github_manifest(url, asset, downloads):
    if "manifest" not in asset:
        return manifest_from_zip(downloads.get(url), url, asset)
    manifest = asset["manifest"]
    digest = asset.get("digest")
    if not digest:
        embedded = manifest_from_zip(downloads.get(url), url, asset)
        if embedded is None or embedded != finalize_manifest(manifest, url, embedded["zipSHA256"]):
            raise ValueError(f"Standalone manifest differs from {url}")
        return embedded
    if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
        raise ValueError(f"Invalid GitHub digest for {url}")
    return finalize_manifest(manifest, url, digest[7:].lower())


def archives(source, stable_only, downloads):
    repositories = source.get("githubRepos", [])
    packages = source.get("packages", [])
    if not isinstance(repositories, list) or not isinstance(packages, list):
        raise ValueError("githubRepos and packages must be arrays")
    entries = []
    waiting = bool(repositories) and not packages
    for repository in repositories:
        selected = None
        if isinstance(repository, dict):
            selected = repository.get("packages")
            if not isinstance(selected, list) or not selected or not all(isinstance(k, str) and k for k in selected):
                raise ValueError("Specify a nonempty packages array for a filtered GitHub repository")
            repository = repository.get("repo")
        assets = release_assets(repository, stable_only, downloads)
        if assets is not None:
            waiting = False
            entries.extend((link, asset, selected) for link, asset in assets)
    for package in packages:
        name = require_object(package, "packages entry").get("name")
        links = package.get("releases")
        if not isinstance(name, str) or not name or not isinstance(links, list) or not links:
            raise ValueError("Each package needs a name and a nonempty releases array")
        for link in links:
            entries.append((link, None, name))
    return None if waiting else entries


def make_listing(source, local_release=None):
    author = require_object(source.get("author"), "author")
    index = {
        "name": source.get("name"),
        "author": author.get("name"),
        "url": source.get("url"),
        "id": source.get("id"),
        "packages": {},
    }
    if local_release:
        base = urllib.parse.urlsplit(index["url"])
        if base.scheme not in {"http", "https"} or base.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("Local release preview requires a loopback VPM index URL")
    else:
        https_url(index["url"])
    for key in ("name", "author", "id"):
        if not isinstance(index[key], str) or not index[key].strip():
            raise ValueError(f"Missing listing {key}")
    listing_metadata(index, source)
    if author.get("url"):
        index["authorUrl"] = https_url(author["url"])
    if source.get("infoLink"):
        info = require_object(source["infoLink"], "infoLink")
        https_url(info.get("url"))
        index["infoLink"] = info
    repositories = source.get("vpmRepos", [])
    if not isinstance(repositories, list):
        raise ValueError("vpmRepos must be an array")
    stable_only = source.get("stableOnly", False)
    if not isinstance(stable_only, bool):
        raise ValueError("stableOnly must be a boolean")
    if local_release and (repositories or source.get("githubRepos")):
        raise ValueError("Local release preview cannot import remote repositories")
    downloads = Downloads()
    entries = archives(source, stable_only, downloads)

    def read_entry(entry):
        url, asset, expected = entry
        if not isinstance(url, str):
            raise ValueError("Expected a ZIP URL")
        if asset is not None:
            manifest = github_manifest(url, asset, downloads)
            if manifest is not None and (expected is None or manifest["name"] in expected):
                return manifest
            return None
        if local_release:
            parsed = urllib.parse.urlsplit(url)
            if (parsed.scheme, parsed.netloc) != (base.scheme, base.netloc):
                raise ValueError("Local release URL must match the preview host")
            filename = urllib.parse.unquote(parsed.path.rsplit("/", 1)[-1])
            path = (local_release / filename).resolve()
            if path.parent != local_release.resolve() or not filename.endswith(".zip"):
                raise ValueError("Invalid local release path")
            with path.open("rb") as stream:
                data = stream.read(MAX_ARCHIVE_BYTES + 1)
            if len(data) > MAX_ARCHIVE_BYTES:
                raise ValueError(f"ZIP too large at {url}")
        else:
            data = downloads.get(url)
        manifest = manifest_from_zip(data, url)
        name = manifest["name"]
        if expected and name != expected:
            raise ValueError(f"Expected {expected}, found {name} in {url}")
        return manifest

    process = map if local_release else ordered_map
    for manifest in process(read_entry, entries or []):
        if manifest is not None:
            merge_version(index, manifest)
    for repository in repositories:
        import_repository(index, repository, downloads)
    if stable_only:
        for name, package in list(index["packages"].items()):
            versions = package["versions"]
            package["versions"] = {v: m for v, m in versions.items() if semver_order(v)[3]}
            if not package["versions"]:
                del index["packages"][name]
    if entries is None and not repositories:
        return index
    if not index["packages"]:
        raise ValueError("No VPM package release was found.")
    return index
