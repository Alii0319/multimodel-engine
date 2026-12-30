"""Safe catalogue-photo cache preparation and bounded image decoding."""

from __future__ import annotations

import json
import os
import shutil
import stat
import uuid
import zipfile
from collections.abc import Iterable
from contextlib import suppress
from hashlib import sha256
from pathlib import Path

from filelock import FileLock, Timeout
from PIL import Image, ImageOps, UnidentifiedImageError

from app.errors import ArtifactError, ImageTooLarge, InvalidImage, UnsupportedImage
from app.services.catalog import safe_relative_path

_SUPPORTED_FORMATS = {"JPEG", "PNG", "WEBP", "JXL"}
_MAX_MEMBER_BYTES = 50_000_000
_MAX_EXPANDED_BYTES = 2_000_000_000


def sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def prepare_image_cache(
    archive_path: Path,
    cache_root: Path,
    image_paths: Iterable[str],
    lock_timeout_seconds: int = 600,
) -> Path:
    """Extract only referenced safe images into a content-versioned cache directory."""

    archive_path = archive_path.expanduser()
    cache_root = cache_root.expanduser()
    if not archive_path.is_file():
        raise ArtifactError(f"Catalogue image archive is missing or not a file: {archive_path}")
    expected_paths = tuple(sorted({safe_relative_path(path) for path in image_paths}))
    if not expected_paths:
        raise ArtifactError("The catalogue contains no image references to prepare.")
    cache_root.mkdir(parents=True, exist_ok=True)
    fingerprint = sha256_file(archive_path)
    cache_root = cache_root.resolve()
    version_dir = cache_root / fingerprint
    photos_dir = version_dir / "photos"
    marker_path = version_dir / "cache-manifest.json"
    locks_dir = cache_root / ".locks"
    locks_dir.mkdir(parents=True, exist_ok=True)
    lock = FileLock(str(locks_dir / f"{fingerprint}.lock"), timeout=lock_timeout_seconds)

    try:
        with lock:
            if _cache_is_usable(photos_dir, marker_path, fingerprint, expected_paths):
                return photos_dir
            if version_dir.is_symlink():
                raise ArtifactError("Image cache version path must not be a symlink.")
            version_dir.mkdir(parents=True, exist_ok=True)
            _remove_photos_tree(photos_dir)
            _remove_interrupted_trees(version_dir)

            try:
                with zipfile.ZipFile(archive_path) as archive:
                    entries = _validated_archive_entries(archive)
                    missing = sorted(set(expected_paths) - set(entries))
                    if missing:
                        sample = ", ".join(missing[:3])
                        raise ArtifactError(
                            f"Catalogue archive is missing {len(missing)} referenced images, "
                            f"including: {sample}"
                        )
                    staging = version_dir / f".photos.tmp-{uuid.uuid4().hex}"
                    staging.mkdir()
                    try:
                        for relative_path in expected_paths:
                            info = entries[relative_path]
                            destination = staging.joinpath(*Path(relative_path).parts)
                            destination.parent.mkdir(parents=True, exist_ok=True)
                            with (
                                archive.open(info, "r") as source,
                                destination.open("xb") as target,
                            ):
                                shutil.copyfileobj(source, target, length=1024 * 1024)
                            if destination.stat().st_size != info.file_size:
                                raise ArtifactError(
                                    "Extracted photo size did not match archive metadata: "
                                    f"{relative_path}"
                                )
                        os.replace(staging, photos_dir)
                    except Exception:
                        _remove_photos_tree(staging)
                        raise
            except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
                if isinstance(exc, ArtifactError):
                    raise
                raise ArtifactError(
                    f"Could not safely prepare catalogue image archive: {exc}"
                ) from exc

            marker_tmp = version_dir / f".cache-manifest.tmp-{uuid.uuid4().hex}"
            marker_tmp.write_text(
                json.dumps(
                    {
                        "archive_sha256": fingerprint,
                        "photo_count": len(expected_paths),
                    },
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
            os.replace(marker_tmp, marker_path)
            return photos_dir
    except Timeout as exc:
        raise ArtifactError(
            "Timed out waiting for another worker to prepare the catalogue image cache; "
            "check cache directory permissions and disk space."
        ) from exc


def _validated_archive_entries(archive: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    entries: dict[str, zipfile.ZipInfo] = {}
    total_uncompressed = 0
    for info in archive.infolist():
        name = (
            info.filename[:-1] if info.is_dir() and info.filename.endswith("/") else info.filename
        )
        safe_name = safe_relative_path(name)
        mode = info.external_attr >> 16
        file_type = stat.S_IFMT(mode)
        if stat.S_ISLNK(mode):
            raise ArtifactError(f"Image archive contains a symlink entry: {info.filename!r}")
        if not info.is_dir() and file_type not in {0, stat.S_IFREG}:
            raise ArtifactError(f"Image archive contains a non-regular entry: {info.filename!r}")
        if info.is_dir():
            continue
        if safe_name in entries:
            raise ArtifactError(f"Image archive contains a duplicate entry: {safe_name!r}")
        if info.file_size < 0 or info.file_size > _MAX_MEMBER_BYTES:
            raise ArtifactError(f"Image archive member exceeds the safe size limit: {safe_name!r}")
        total_uncompressed += info.file_size
        if total_uncompressed > _MAX_EXPANDED_BYTES:
            raise ArtifactError("Image archive expands beyond the 2 GB safety limit.")
        entries[safe_name] = info
    return entries


def _cache_is_usable(
    photos_dir: Path,
    marker_path: Path,
    fingerprint: str,
    expected_paths: tuple[str, ...],
) -> bool:
    if (
        photos_dir.is_symlink()
        or not photos_dir.is_dir()
        or marker_path.is_symlink()
        or not marker_path.is_file()
    ):
        return False
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if marker != {"archive_sha256": fingerprint, "photo_count": len(expected_paths)}:
        return False
    expected = set(expected_paths)
    actual: set[str] = set()
    for current_root, directories, files in os.walk(photos_dir, followlinks=False):
        root = Path(current_root)
        for directory in directories:
            path = root / directory
            if path.is_symlink():
                return False
        for filename in files:
            path = root / filename
            if path.is_symlink() or not path.is_file():
                return False
            actual.add(path.relative_to(photos_dir).as_posix())
    return actual == expected


def _remove_photos_tree(path: Path) -> None:
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        path.unlink(missing_ok=True)
    elif path.exists():
        shutil.rmtree(path)


def _remove_interrupted_trees(version_dir: Path) -> None:
    for path in version_dir.glob(".photos.tmp-*"):
        _remove_photos_tree(path)
    for path in version_dir.glob(".cache-manifest.tmp-*"):
        path.unlink(missing_ok=True)


def decode_uploaded_image(image_bytes: bytes, max_pixels: int) -> Image.Image:
    """Decode one allowed image by content, orient it, and return a detached RGB copy."""

    if not image_bytes:
        raise InvalidImage("The uploaded image is empty.")
    # Register the optional JPEG XL plugin. It recognizes JXL bytes even when the filename is .jpg.
    with suppress(ImportError):
        import pillow_jxl  # noqa: F401
    try:
        from io import BytesIO

        with Image.open(BytesIO(image_bytes)) as source:
            if source.format not in _SUPPORTED_FORMATS:
                raise UnsupportedImage()
            if getattr(source, "n_frames", 1) != 1:
                raise UnsupportedImage(
                    "Animated and multi-frame uploads are not supported; upload one still frame."
                )
            width, height = source.size
            if width <= 0 or height <= 0 or width * height > max_pixels:
                raise ImageTooLarge(
                    f"Image dimensions exceed the configured {max_pixels:,}-pixel limit."
                )
            source.load()
            oriented = ImageOps.exif_transpose(source)
            try:
                return oriented.convert("RGB")
            finally:
                if oriented is not source:
                    oriented.close()
    except (UnsupportedImage, ImageTooLarge):
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ImageTooLarge(
            "The uploaded image exceeds Pillow's decompression protection limit."
        ) from exc
    except UnidentifiedImageError as exc:
        raise UnsupportedImage() from exc
    except (OSError, ValueError, SyntaxError) as exc:
        raise InvalidImage("The uploaded image is malformed or truncated.") from exc
