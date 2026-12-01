"""Wait for a published npm package to serve the tested archive."""

import argparse
import base64
import hashlib
import json
import time
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

if __package__:
    from .release import package_manifest, verified_archive
else:
    from release import package_manifest, verified_archive


def tarball_digest(source):
    digest = hashlib.sha512()
    received = 0
    for block in iter(lambda: source.read(256 * 1024), b""):
        digest.update(block)
        received += len(block)
    # Bounded HTTPResponse reads may return EOF without raising IncompleteRead.
    length = source.headers.get("Content-Length")
    if length is not None and not source.chunked and received < int(length):
        raise ConnectionError(f"Tarball download ended after {received} of {length} bytes")
    return digest.digest()


def verify_registry(archive: Path, *, attempts=40, interval=15):
    manifest = package_manifest(archive)
    package, version = manifest["name"], manifest["version"]
    label = f"{package}@{version}"
    registry = "https://registry.npmjs.org"
    index = Request(f"{registry}/{package.replace('/', '%2f')}", headers={
        "Accept": "application/vnd.npm.install-v1+json; q=1.0, application/json; q=0.8, */*",
    })
    tarball = f"{registry}/{package}/-/{package.split('/')[-1]}-{version}.tgz"
    with archive.open("rb") as source:
        digest = hashlib.file_digest(source, "sha512").digest()
    integrity = "sha512-" + base64.b64encode(digest).decode("ascii")
    for attempt in range(1, attempts + 1):
        try:
            with urlopen(index, timeout=30) as source:
                versions = json.load(source)["versions"]
            if version not in versions:
                raise URLError(f"{label} is not in the npm install index yet")
            metadata = versions[version]
            if (metadata["name"], metadata["version"], metadata["dist"]["integrity"],
                    metadata["dist"]["tarball"]) != (package, version, integrity, tarball):
                raise ValueError(f"Registry metadata differs from the tested archive: {label}")
            with urlopen(tarball, timeout=30) as source:
                actual = tarball_digest(source)
            if digest != actual:
                raise ValueError(f"Registry tarball checksum mismatch: {label}")
            print(f"Verified registry tarball for {label}")
            return
        except (HTTPError, URLError, TimeoutError, ConnectionError, IncompleteRead) as error:
            if isinstance(error, HTTPError):
                error.close()
                if error.code not in (404, 408, 429) and not 500 <= error.code < 600:
                    raise
            if attempt == attempts:
                raise RuntimeError(f"Registry verification exhausted for {label}: {error}") from error
            print(f"{label}: {error}; retrying verification ({attempt}/{attempts})", flush=True)
            time.sleep(interval)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("package")
    args = parser.parse_args()
    verify_registry(verified_archive(args.directory, args.package))
