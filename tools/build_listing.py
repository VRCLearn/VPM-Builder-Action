"""Build an independent catalog or the website of a single Unity package."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile

if __package__:
    from .build_vpm_site import SITE, build
    from .localize_vpm_index import read_object
    from .package_source import package_source
    from .vpm_index import make_listing
else:
    from build_vpm_site import SITE, build
    from localize_vpm_index import read_object
    from package_source import package_source
    from vpm_index import make_listing


ROOT = Path(__file__).resolve().parents[1]


def build_listing(source, output, local_release=None, *, project=None, package=None, repository=None, base_url=None):
    if output.exists() or output.is_symlink() or output.resolve().is_relative_to(SITE):
        raise ValueError("Choose a new output directory outside site/")
    package_id = None
    if project:
        package_id, config = package_source(project, package, repository, base_url)
        if source:
            overrides = read_object(source)
            if overrides.keys() - {"theme", "bannerUrl", "bannerDarkUrl", "faviconUrl", "faviconDarkUrl", "infoLink"}:
                raise ValueError("The package site configuration only accepts display options")
            config.update(overrides)
    else:
        if not source or package or repository or base_url:
            raise ValueError("Use --source for a catalog or --project with --repository and --base-url for one package")
        config = read_object(source)
    listing = make_listing(config, local_release, package_id=package_id)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".vpm-catalog-", dir=output.parent) as stage:
        index = Path(stage) / "index.json"
        index.write_text(json.dumps(listing, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        site = Path(stage) / "site"
        build(index, site, source, config=config, github_releases=local_release is None, local_release=local_release)
        subprocess.run(["node", str(ROOT / "tools/build-material.mjs"), str(site.resolve())], check=True)
        site.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="catalog source.json or optional package site theme and images")
    parser.add_argument("--output", required=True, type=Path, help="new site output directory")
    parser.add_argument("--project", type=Path, help="Unity project root for a single-package site")
    parser.add_argument("--package", help="embedded package directory relative to the project")
    parser.add_argument("--repository", help="GitHub owner/repository for a single package")
    parser.add_argument("--base-url", help="public Pages root for a single package")
    parser.add_argument("--local-release", type=Path, help="directory serving attachments for a loopback catalog preview")
    args = parser.parse_args()
    try:
        build_listing(**vars(args))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"VPM listing build failed: {error}\n")
    print(f"Built VPM package listing in {args.output}")


if __name__ == "__main__":
    main()
