"""Skip scheduled Pages uploads when the generated site matches the deployed site."""

import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.parse import urljoin

if __package__:
    from .vpm_index import download
else:
    from vpm_index import download


def prepare_site(site, scheduled):
    marker = site / "site.sha256"
    digest = hashlib.sha256()
    for path in sorted(site.rglob("*"), key=lambda item: item.relative_to(site).as_posix()):
        if path.is_file() and path != marker:
            digest.update(path.relative_to(site).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    fingerprint = digest.hexdigest().encode("ascii")
    marker.write_bytes(fingerprint)
    if scheduled:
        source = json.loads((site / "index.json").read_bytes())["url"]
        try:
            return download(urljoin(source, marker.name), limit=64) != fingerprint
        except (OSError, ValueError):
            # A first deployment or an unavailable marker requires a fresh upload.
            return True
    return True


if __name__ == "__main__":
    ready = prepare_site(Path(sys.argv[1]), os.environ.get("GITHUB_EVENT_NAME") == "schedule")
    print("ready=" + str(ready).lower())
