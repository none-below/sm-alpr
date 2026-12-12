# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 zero-below
"""Stub files for produced attachments that are too large to commit.

GitHub rejects any file over 100 MiB, so a large production (drone video, for
example) is kept outside the repository. A stub named <attachment>.stub.json
sits where the file would be and records its size and SHA-256:

    {
      "name": "Video_0928.mp4",
      "bytes": 761829075,
      "sha256": "<64 hex>",
      "fetched": "2026-11-30",
      "reason": "..."
    }

`fetched` is the UTC date of the download the hash was taken from.

pra_download.py skips a stubbed attachment by name instead of downloading it
again on every run, and writes the stub itself when a download is over the
limit. build_pra_registry.py lists a stubbed file among the files produced,
without a link.

A stubbed attachment is skipped by name, the same rule pra_download applies to
PDFs already on disk, so a different file uploaded later under the same name is
not noticed. To re-check one, move its stub aside and run pra_download for that
request: the fresh download gets a new stub, whose SHA-256 can be compared with
the old one.
"""
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

STUB_SUFFIX = ".stub.json"

# GitHub blocks a push that contains a file larger than 100 MiB.
GIT_FILE_LIMIT = 100 * 1024 * 1024

DEFAULT_REASON = ("Larger than GitHub's 100 MiB file limit; "
                  "kept outside the repository.")

_SHA256_RE = re.compile(r"[0-9a-f]{64}")


class StubMismatch(Exception):
    """A file's bytes differ from the stub already recorded for its name."""


def is_stub(name: str) -> bool:
    return name.endswith(STUB_SUFFIX) and len(name) > len(STUB_SUFFIX)


def stubbed_name(stub_name: str) -> str:
    """The attachment filename a stub stands for."""
    return stub_name[: -len(STUB_SUFFIX)]


def stub_path(file_path: Path) -> Path:
    return file_path.with_name(file_path.name + STUB_SUFFIX)


def stubbed_names(folder: Path) -> set[str]:
    """Attachment filenames that have a stub in `folder`."""
    return {stubbed_name(p.name) for p in folder.iterdir()
            if p.is_file() and is_stub(p.name)}


def read_stub(path: Path) -> dict:
    """Load and check a stub. Raises ValueError naming the file if it is
    malformed, so a bad stub fails a build instead of hiding a file."""
    try:
        stub = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        raise ValueError(f"{path}: not valid JSON ({e})") from e
    if not isinstance(stub, dict):
        raise ValueError(f"{path}: stub must be a JSON object")
    if stub.get("name") != stubbed_name(path.name):
        raise ValueError(f"{path}: \"name\" must be {stubbed_name(path.name)!r}")
    size = stub.get("bytes")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        raise ValueError(f"{path}: \"bytes\" must be a positive integer")
    sha = stub.get("sha256")
    if not isinstance(sha, str) or not _SHA256_RE.fullmatch(sha):
        raise ValueError(f"{path}: \"sha256\" must be 64 lowercase hex digits")
    return stub


def _sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_stub(file_path: Path, *, reason: str = DEFAULT_REASON,
               fetched: str | None = None) -> Path:
    """Write the stub for `file_path` next to it and return the stub's path.

    An existing stub with the same SHA-256 is left untouched, so its original
    `fetched` date survives a re-download. One with a different SHA-256 raises
    StubMismatch and is also left untouched: the stub records which bytes were
    produced first, and must not be replaced silently."""
    stub = stub_path(file_path)
    sha = _sha256(file_path)
    if stub.exists():
        old = read_stub(stub)
        if old["sha256"] != sha:
            raise StubMismatch(
                f"{file_path.name}: SHA-256 {sha} differs from the stub's "
                f"{old['sha256']}")
        return stub
    record = {
        "name": file_path.name,
        "bytes": file_path.stat().st_size,
        "sha256": sha,
        "fetched": fetched or datetime.now(UTC).date().isoformat(),
        "reason": reason,
    }
    stub.write_text(json.dumps(record, indent=2) + "\n")
    return stub
