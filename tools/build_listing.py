"""Build a VPM site from the repository's root source.json."""

import argparse
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

if __package__:
    from .build_vpm_site import SITE, build
    from .localize_vpm_index import read_object
    from .render_index import render
    from .vpm_index import make_listing
else:
    from build_vpm_site import SITE, build
    from localize_vpm_index import read_object
    from render_index import render
    from vpm_index import make_listing


ROOT = Path(__file__).resolve().parents[1]


def build_listing(project, output, local_release=None, *, index_script=None, config_flag=None, indent=4):
    project = project.resolve(strict=True)
    source = project / "source.json"
    try:
        mode = source.lstat().st_mode
    except FileNotFoundError:
        print("Skipping website build because the repository root has no source.json.")
        return False
    if not stat.S_ISREG(mode):
        raise ValueError(f"Expected a regular file at {source}")
    if output.exists() or output.is_symlink() or output.resolve().is_relative_to(SITE):
        raise ValueError("Choose a new output directory outside site/")
    config = read_object(source)

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".vpm-catalog-", dir=output.parent) as stage:
        index = Path(stage).resolve() / "index.json"
        site = index.parent / "site"
        if index_script:
            args = [config_flag, source.name] if config_flag else []
            subprocess.run([sys.executable, "-B", "--", index_script, *args, "--output", index],
                           cwd=project, check=True)
            render(index, source, site, indent)
        else:
            listing = make_listing(config, local_release)
            index.write_text(json.dumps(listing, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            build(index, site, source, config=config, github_releases=local_release is None, local_release=local_release)
        subprocess.run(["node", str(ROOT / "tools/build-material.mjs"), str(site)], check=True)
        if not index_script and not listing["packages"]:
            # Validate the theme and artwork above, but never publish an empty index.
            print("Skipping deployment until a configured repository publishes its first release.")
            return False
        site.rename(output)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd(), help="repository root (default: current directory)")
    parser.add_argument("--output", required=True, type=Path, help="new site output directory")
    parser.add_argument("--index-script", help="trusted Python catalog builder relative to the repository root")
    parser.add_argument("--config-flag", help="option passing source.json to the catalog builder")
    parser.add_argument("--indent", type=int, default=4, help="JSON indentation for a custom index")
    parser.add_argument("--local-release", type=Path, help="directory serving attachments for a loopback catalog preview")
    args = parser.parse_args()
    try:
        built = build_listing(**vars(args))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"VPM listing build failed: {error}\n")
    if built:
        print(f"Built VPM package listing in {args.output}")


if __name__ == "__main__":
    main()
