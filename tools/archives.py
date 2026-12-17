"""Deterministic UnityPackage records shared by the package and catalog examples."""

import gzip
from io import BytesIO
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


def verify_unitypackage(path, expected):
    with path.open("rb") as raw:
        header = raw.read(23)
    if header[:4] != b"\x1f\x8b\x08\x08" or header[10:] != b"archtemp.tar\x00":
        raise ValueError(f"{path.name} must use the Unity gzip header")
    remaining = expected.copy()
    with gzip.open(path, "rb") as stream, tarfile.open(fileobj=stream, mode="r|") as archive:
        for member in archive:
            if member.name not in remaining:
                raise ValueError(f"Unexpected UnityPackage entry: {member.name}")
            data = remaining.pop(member.name)
            if data is None:
                valid = member.isdir() and not member.size
            else:
                valid = member.isfile() and member.size == len(data) and archive.extractfile(member).read() == data
            if not valid:
                raise ValueError(f"UnityPackage contents differ at {member.name}")
        # Read the trailer so gzip also verifies the CRC.
        while stream.read(1024 * 1024):
            pass
    if remaining:
        raise ValueError(f"Missing UnityPackage entry: {next(iter(remaining))}")
