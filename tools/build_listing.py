"""Build a VPM site from the repository's source.json or embedded Unity package."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

if __package__:
    from .build_vpm_site import SITE, build
    from .localize_vpm_index import read_object
    from .package_source import package_source
    from .render_index import render
    from .vpm_index import make_listing
else:
    from build_vpm_site import SITE, build
    from localize_vpm_index import read_object
    from package_source import package_source
    from render_index import render
    from vpm_index import make_listing


ROOT = Path(__file__).resolve().parents[1]


def build_listing(project, output, local_release=None, *, package=None, repository=None, base_url=None,
                  index_script=None, config_flag=None, indent=4):
    if output.exists() or output.is_symlink() or output.resolve().is_relative_to(SITE):
        raise ValueError("Choose a new output directory outside site/")
    project = project.resolve(strict=True)
    source = project / "source.json"
    if source.is_symlink():
        raise ValueError("Use a regular file for source.json")
    package_id = None
    try:
        config = read_object(source)
    except FileNotFoundError:
        source = None
        package_id, config = package_source(project, package or None, repository, base_url)

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".vpm-catalog-", dir=output.parent) as stage:
        index = Path(stage).resolve() / "index.json"
        site = index.parent / "site"
        if source and index_script:
            args = [config_flag, source.name] if config_flag else []
            subprocess.run([sys.executable, "-B", "--", index_script, *args, "--output", index],
                           cwd=project, check=True)
            render(index, source, site, indent)
        else:
            listing = make_listing(config, local_release, package_id=package_id)
            index.write_text(json.dumps(listing, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            build(index, site, source, config=config, github_releases=local_release is None, local_release=local_release)
        subprocess.run(["node", str(ROOT / "tools/build-material.mjs"), str(site)], check=True)
        site.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd(), help="repository root (default: current directory)")
    parser.add_argument("--output", required=True, type=Path, help="new site output directory")
    parser.add_argument("--package", help="embedded package directory relative to the project")
    parser.add_argument("--repository", help="GitHub owner/repository when source.json is absent")
    parser.add_argument("--base-url", help="public Pages root when source.json is absent")
    parser.add_argument("--index-script", help="trusted Python catalog builder relative to the repository root")
    parser.add_argument("--config-flag", help="option passing source.json to the catalog builder")
    parser.add_argument("--indent", type=int, default=4, help="JSON indentation for a custom index")
    parser.add_argument("--local-release", type=Path, help="directory serving attachments for a loopback catalog preview")
    args = parser.parse_args()
    try:
        build_listing(**vars(args))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"VPM listing build failed: {error}\n")
    print(f"Built VPM package listing in {args.output}")


if __name__ == "__main__":
    main()
