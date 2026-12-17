"""Build the VPM index and Material site for Pages or a local preview."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from build_vpm_site import SITE, build
from localize_vpm_index import read_object
from vpm_index import make_listing


ROOT = Path(__file__).resolve().parents[1]


def build_listing(source, output, local_release=None):
    if output.exists() or output.is_symlink() or output.resolve().is_relative_to(SITE):
        raise ValueError("Choose a new output directory outside site/")
    listing = make_listing(read_object(source), local_release)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".vpm-catalog-", dir=output.parent) as stage:
        index = Path(stage) / "index.json"
        index.write_text(json.dumps(listing, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        site = Path(stage) / "site"
        build(index, site, source, github_releases=local_release is None, local_release=local_release)
        subprocess.run(["node", str(ROOT / "tools/build-material.mjs"), str(site.resolve())], check=True)
        site.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="listing source.json")
    parser.add_argument("--output", required=True, type=Path, help="new site output directory")
    parser.add_argument("--local-release", type=Path, help="directory serving attachments for a loopback preview")
    args = parser.parse_args()
    try:
        build_listing(args.source, args.output, args.local_release)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"VPM listing build failed: {error}\n")
    print(f"Built VPM package listing in {args.output}")


if __name__ == "__main__":
    main()
