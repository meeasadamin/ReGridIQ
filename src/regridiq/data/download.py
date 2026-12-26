"""Download the public datasets into data/raw and unpack the archives.

Downloaded files are data we did not write, so this module is careful with them:

* it streams to a .part file and renames it only when the download is complete and checked;
* it checks the size and SHA-256 when sources.py knows them;
* it refuses archive entries that would land outside their folder, and links ("zip slip").
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import httpx

from regridiq.data.sources import ALL_SOURCES, Source

Progress = Callable[[Source, int, int | None], None]  # source, bytes so far, total if known

_CHUNK = 1 << 20  # 1 MiB
_TIMEOUT = httpx.Timeout(30.0, read=120.0)


class DownloadError(RuntimeError):
    """A file could not be downloaded or unpacked, or failed its checks."""


@dataclass(frozen=True)
class Fetched:
    """The result of fetching one source: a path, or the reason it failed."""

    source: Source
    path: Path | None
    error: str | None = None


def target_path(source: Source, raw_dir: Path) -> Path:
    return raw_dir / source.group / source.filename


def unpacked_dir(archive: Path) -> Path:
    """Archives unpack into a folder named after them: precon-house-1-10.rar -> precon-house-1-10/."""
    return archive.with_suffix("")


def download(
    source: Source,
    raw_dir: Path,
    *,
    client: httpx.Client,
    force: bool = False,
    progress: Progress | None = None,
) -> Path:
    """Download one source into raw_dir/<group>/<filename> and return the path.

    A file that is already there is kept, unless force is set.
    """
    dest = target_path(source, raw_dir)
    if dest.exists() and not force:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    digest = hashlib.sha256()
    size = 0
    try:
        with client.stream("GET", source.url, follow_redirects=True) as response:
            response.raise_for_status()
            header = response.headers.get("content-length")
            total = int(header) if header and header.isdigit() else source.size_bytes
            with part.open("wb") as file:
                for chunk in response.iter_bytes(_CHUNK):
                    file.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
                    if progress is not None:
                        progress(source, size, total)
        _check(source, size, digest.hexdigest())
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    part.replace(dest)
    return dest


def _check(source: Source, size: int, sha256: str) -> None:
    if source.size_bytes is not None and size != source.size_bytes:
        raise DownloadError(
            f"{source.filename}: expected {source.size_bytes:,} bytes but got {size:,}. "
            "The file may have changed: check the source and update sources.py."
        )
    if source.sha256 is not None and sha256 != source.sha256:
        raise DownloadError(f"{source.filename}: the SHA-256 checksum does not match")


def unpack(archive: Path, dest: Path, *, force: bool = False) -> Path:
    """Unpack a .zip or .rar archive into dest (kept if already unpacked, unless force)."""
    if dest.is_dir() and any(dest.iterdir()) and not force:
        return dest
    if force and dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    suffix = archive.suffix.lower()
    if suffix == ".zip":
        _unpack_zip(archive, dest)
    elif suffix == ".rar":
        _unpack_rar(archive, dest)
    else:
        raise DownloadError(f"Don't know how to unpack {archive.name}")
    _check_inside(dest)
    return dest


def _unpack_zip(archive: Path, dest: Path) -> None:
    root = dest.resolve()
    with zipfile.ZipFile(archive) as zf:
        for name in zf.namelist():
            if not (root / name).resolve().is_relative_to(root):
                raise DownloadError(f"{archive.name}: entry {name!r} would land outside {dest}")
        zf.extractall(root)


def _unpack_rar(archive: Path, dest: Path) -> None:
    command = _rar_command(archive, dest)
    if command is None:
        raise DownloadError(
            f"No program to unpack {archive.name}. Windows 10 and later can (its tar.exe); "
            "elsewhere install bsdtar (libarchive), unrar or 7-Zip."
        )
    subprocess.run(command, check=True, capture_output=True)


def _rar_command(archive: Path, dest: Path) -> list[str] | None:
    """A command that unpacks a .rar archive, or None if this machine has none."""
    tars = [shutil.which("bsdtar"), shutil.which("tar")]
    if os.name == "nt":  # Windows' own tar.exe is bsdtar, which reads .rar
        tars.append(str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tar.exe"))
    for tar in tars:
        if tar and Path(tar).exists() and _is_bsdtar(tar):
            # bsdtar refuses ".." and absolute paths unless told otherwise.
            return [tar, "-x", "-f", str(archive), "-C", str(dest)]
    unrar = shutil.which("unrar") or _existing(r"C:\Program Files\WinRAR\UnRAR.exe")
    if unrar:
        return [unrar, "x", "-o+", "-idq", str(archive), f"{dest}{os.sep}"]
    seven_zip = (
        shutil.which("7z") or shutil.which("7za") or _existing(r"C:\Program Files\7-Zip\7z.exe")
    )
    if seven_zip:
        return [seven_zip, "x", "-y", f"-o{dest}", str(archive)]
    return None


def _is_bsdtar(tar: str) -> bool:
    try:
        result = subprocess.run([tar, "--version"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return "bsdtar" in result.stdout or "libarchive" in result.stdout


def _existing(path: str) -> str | None:
    return path if Path(path).is_file() else None


def _check_inside(dest: Path) -> None:
    """Fail if unpacking left links, or anything outside dest."""
    root = dest.resolve()
    for path in dest.rglob("*"):
        if path.is_symlink():
            raise DownloadError(f"Unpacked archive contains a link: {path}")
        if not path.resolve().is_relative_to(root):
            raise DownloadError(f"Unpacked file outside {dest}: {path}")


def fetch_all(
    sources: Iterable[Source],
    raw_dir: Path,
    *,
    force: bool = False,
    client: httpx.Client | None = None,
    progress: Progress | None = None,
) -> list[Fetched]:
    """Download (and unpack) every source. One failure does not stop the others."""
    own_client = client is None
    http = client or httpx.Client(timeout=_TIMEOUT, follow_redirects=True)
    results: list[Fetched] = []
    try:
        for source in sources:
            try:
                path = download(source, raw_dir, client=http, force=force, progress=progress)
                if source.unpack:
                    unpack(path, unpacked_dir(path), force=force)
                results.append(Fetched(source, path))
            except (httpx.HTTPError, DownloadError, OSError, subprocess.CalledProcessError) as exc:
                results.append(Fetched(source, None, f"{type(exc).__name__}: {exc}"))
    finally:
        if own_client:
            http.close()
    return results


def status(raw_dir: Path) -> dict[str, tuple[int, int]]:
    """For each data group: (files downloaded, files listed)."""
    counts: dict[str, tuple[int, int]] = {}
    for source in ALL_SOURCES:
        have, total = counts.get(source.group, (0, 0))
        counts[source.group] = (have + target_path(source, raw_dir).exists(), total + 1)
    return counts
