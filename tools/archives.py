"""Deterministic UnityPackage records shared by the package and catalog examples."""

import gzip
from io import BytesIO
import re
import tarfile


def write_unitypackage(path, records):
    with path.open("xb") as raw, gzip.GzipFile(
        filename="archtemp.tar", mode="wb", fileobj=raw, mtime=0
    ) as compressed, tarfile.open(fileobj=compressed, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, data in records.items():
            member = tarfile.TarInfo(name)
            if data is None:
                member.type, member.mode = tarfile.DIRTYPE, 0o755
                archive.addfile(member)
            else:
                member.size, member.mode = len(data), 0o644
                archive.addfile(member, BytesIO(data))


def verify_unitypackage(path, expected=None):
    """Check the Unity container, and exact record bytes for locally built archives."""
    with path.open("rb") as raw:
        header = raw.read(10)
        if len(header) != 10 or header[:3] != b"\x1f\x8b\x08" or not header[3] & 8:
            raise ValueError(f"{path.name} must use the Unity gzip header")
        if header[3] & 4:
            raw.seek(int.from_bytes(raw.read(2), "little"), 1)
        if raw.read(13) != b"archtemp.tar\x00":
            raise ValueError(f"{path.name} must use the Unity gzip header")
    remaining = expected.copy() if expected is not None else None
    seen, records = set(), {}
    with gzip.open(path, "rb") as stream, tarfile.open(fileobj=stream, mode="r|") as archive:
        for member in archive:
            guid, separator, field = member.name.partition("/")
            if member.name in seen or not re.fullmatch("[0-9a-f]{32}", guid):
                raise ValueError(f"Invalid or duplicate UnityPackage entry: {member.name}")
            seen.add(member.name)
            if separator and member.isfile() and field in {"asset", "asset.meta", "pathname", "preview.png"}:
                records.setdefault(guid, set()).add(field)
            elif separator or not member.isdir() or member.size:
                raise ValueError(f"Invalid UnityPackage entry: {member.name}")
            if remaining is None:
                continue
            if member.name not in remaining:
                raise ValueError(f"Unexpected UnityPackage entry: {member.name}")
            data = remaining.pop(member.name)
            if data is None:
                valid = member.isdir()
            else:
                valid = member.isfile() and member.size == len(data) and archive.extractfile(member).read() == data
            if not valid:
                raise ValueError(f"UnityPackage contents differ at {member.name}")
        # Read the trailer so gzip also verifies the CRC.
        while stream.read(1024 * 1024):
            pass
    if not records or any(not {"pathname", "asset.meta"} <= fields for fields in records.values()):
        raise ValueError("Each UnityPackage record needs pathname and asset.meta")
    if remaining:
        raise ValueError(f"Missing UnityPackage entry: {next(iter(remaining))}")
