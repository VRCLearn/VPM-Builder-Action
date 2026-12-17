"""Apply listing metadata to a custom VPM index and render it for Pages."""

import argparse
import json
from pathlib import Path

if __package__:
    from .build_vpm_site import build
    from .localize_vpm_index import listing_metadata, read_object
else:
    from build_vpm_site import build
    from localize_vpm_index import listing_metadata, read_object


def render(index_path, source, output, indent):
    index = read_object(index_path)
    if not any(package.get("versions") for package in index["packages"].values()):
        raise ValueError("No VPM package release was found.")
    listing_metadata(index, read_object(source), str(source))
    payload = json.dumps(index, ensure_ascii=False, indent=indent) + "\n"
    index_path.write_text(payload, encoding="utf-8", newline="\n")
    build(index_path, output, source, github_releases=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--indent", type=int, default=4)
    args = parser.parse_args()
    render(args.index, args.source, args.output, args.indent)
