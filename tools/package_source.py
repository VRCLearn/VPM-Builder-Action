"""Derive a package website from one embedded package and its own releases."""

from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from .build_package import REPOSITORY, load_manifest, package_directory
    from .localize_vpm_index import PACKAGE_FIELDS, validate_localizations
else:
    from build_package import REPOSITORY, load_manifest, package_directory
    from localize_vpm_index import PACKAGE_FIELDS, validate_localizations


def package_source(project, package, repository, base_url):
    if not repository or not REPOSITORY.fullmatch(repository):
        raise ValueError("Provide the GitHub owner/repository")
    page = urlsplit(base_url or "")
    if (page.scheme != "https" or not page.hostname or page.username is not None
            or page.query or page.fragment):
        raise ValueError("Provide the public HTTPS site address without a query or fragment")
    manifest = load_manifest(package_directory(Path(project).resolve(), package))
    name = manifest["name"]
    source = {
        "name": manifest["displayName"],
        "id": name + ".listing",
        "description": manifest.get("description", ""),
        "author": manifest["author"],
        "url": base_url.rstrip("/") + "/index.json",
        "infoLink": {"url": f"https://github.com/{repository}", "text": "Source and documentation"},
        "githubRepos": [repository],
    }
    localizations = validate_localizations(manifest, "package.json", PACKAGE_FIELDS)
    if localizations:
        source["localizations"] = {
            tag: {("name" if key == "displayName" else key): value for key, value in fields.items()}
            for tag, fields in localizations.items()
        }
    return name, source
