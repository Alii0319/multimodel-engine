from __future__ import annotations

import io
import stat
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from conftest import make_image_bytes
from PIL import Image

from app.errors import ArtifactError, ImageTooLarge, InvalidImage, UnsupportedImage
from app.services.assets import decode_uploaded_image, prepare_image_cache, sha256_file


@pytest.mark.parametrize("image_format", ["JPEG", "PNG", "WEBP"])
def test_supported_still_images_decode_to_rgb(image_format: str) -> None:
    image_bytes = make_image_bytes(image_format=image_format)

    decoded = decode_uploaded_image(image_bytes, max_pixels=1_000_000)

    assert decoded.mode == "RGB"
    assert decoded.size == (16, 12)
    decoded.close()


def test_image_bytes_are_detected_independent_of_filename_and_mime() -> None:
    # The decoder accepts bytes only. The HTTP route does not trust `watch.jpg` or image/jpeg.
    image_bytes = make_image_bytes(image_format="PNG")
    decoded = decode_uploaded_image(image_bytes, max_pixels=1_000_000)
    assert decoded.size == (16, 12)
    decoded.close()


def test_jpeg_xl_upload_with_jpg_name_is_decoded_by_content() -> None:
    pytest.importorskip("pillow_jxl")
    source = Image.new("RGB", (12, 8), (80, 30, 160))
    output = io.BytesIO()
    try:
        source.save(output, format="JXL")
    except (KeyError, OSError, ValueError) as exc:
        pytest.skip(f"Installed JPEG XL plugin has no encoder for generated fixtures: {exc}")
    finally:
        source.close()
    jxl_bytes = output.getvalue()

    decoded = decode_uploaded_image(jxl_bytes, max_pixels=1_000_000)

    assert decoded.mode == "RGB"
    assert decoded.size == (12, 8)
    decoded.close()


def test_exif_orientation_is_applied_before_rgb_conversion() -> None:
    image_bytes = make_image_bytes(size=(8, 4), image_format="JPEG", exif_orientation=6)

    decoded = decode_uploaded_image(image_bytes, max_pixels=1_000_000)

    assert decoded.size == (4, 8)
    decoded.close()


def test_empty_truncated_unsupported_and_multi_frame_inputs_are_rejected() -> None:
    with pytest.raises(InvalidImage, match="empty"):
        decode_uploaded_image(b"", max_pixels=1_000_000)
    with pytest.raises(UnsupportedImage):
        decode_uploaded_image(b"not an image", max_pixels=1_000_000)

    truncated = make_image_bytes()[:-20]
    with pytest.raises((InvalidImage, UnsupportedImage)):
        decode_uploaded_image(truncated, max_pixels=1_000_000)

    first = Image.new("RGB", (8, 8), "red")
    second = Image.new("RGB", (8, 8), "blue")
    output = io.BytesIO()
    try:
        first.save(
            output, format="WEBP", save_all=True, append_images=[second], duration=50, loop=0
        )
        animated = output.getvalue()
    finally:
        first.close()
        second.close()
    with pytest.raises(UnsupportedImage, match="multi-frame"):
        decode_uploaded_image(animated, max_pixels=1_000_000)


def test_decoded_pixel_limit_is_enforced_before_image_load() -> None:
    image_bytes = make_image_bytes(size=(16, 12))
    with pytest.raises(ImageTooLarge, match="pixel limit"):
        decode_uploaded_image(image_bytes, max_pixels=100)


def test_cache_extracts_only_referenced_images_and_is_repeatable(
    asset_bundle: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    _, _, archive_path = asset_bundle
    cache_root = tmp_path / "cache"
    paths = ("images/000/watch.jpg", "images/000/swatch.jpg", "images/000/bottle.jpg")

    first = prepare_image_cache(archive_path, cache_root, paths)
    again = prepare_image_cache(archive_path, cache_root, paths)

    assert first == again
    assert first.is_dir()
    assert (first / paths[0]).is_file()
    assert len([path for path in first.rglob("*") if path.is_file()]) == len(paths)
    assert not (first / "cache-manifest.json").exists()
    assert sha256_file(archive_path) in str(first)


def test_stale_cache_selects_new_archive_fingerprint(
    asset_bundle: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    _, _, archive_path = asset_bundle
    paths = ("images/000/watch.jpg", "images/000/swatch.jpg", "images/000/bottle.jpg")
    cache_root = tmp_path / "cache"
    previous = prepare_image_cache(archive_path, cache_root, paths)
    old_image = (previous / paths[0]).read_bytes()
    replacement = make_image_bytes(color=(1, 2, 3))
    replacement_archive = tmp_path / "replacement.zip"
    with zipfile.ZipFile(replacement_archive, "w") as archive:
        for path in paths:
            archive.writestr(
                path, replacement if path == paths[0] else (previous / path).read_bytes()
            )

    current = prepare_image_cache(replacement_archive, cache_root, paths)

    assert current != previous
    assert (current / paths[0]).read_bytes() != old_image
    assert previous.is_dir()  # Old server generations keep using their immutable photo path.


def test_incomplete_cache_is_rebuilt_and_interrupted_staging_removed(
    asset_bundle: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    _, _, archive_path = asset_bundle
    paths = ("images/000/watch.jpg", "images/000/swatch.jpg", "images/000/bottle.jpg")
    fingerprint = sha256_file(archive_path)
    version = tmp_path / "cache" / fingerprint
    photos = version / "photos"
    photos.mkdir(parents=True)
    (photos / "partial.txt").write_text("not a photo")
    interrupted = version / ".photos.tmp-leftover"
    interrupted.mkdir()
    (interrupted / "partial.txt").write_text("unfinished")

    result = prepare_image_cache(archive_path, tmp_path / "cache", paths)

    assert set(
        path.relative_to(result).as_posix() for path in result.rglob("*") if path.is_file()
    ) == set(paths)
    assert not interrupted.exists()


@pytest.mark.parametrize("member_name", ["../escaped.jpg", "/absolute.jpg", "images\\bad.jpg"])
def test_archive_path_traversal_is_rejected(member_name: str, tmp_path: Path) -> None:
    archive_path = tmp_path / "malicious.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(member_name, b"malicious")

    with pytest.raises(ArtifactError):
        prepare_image_cache(archive_path, tmp_path / "cache", ("safe.jpg",))
    assert not (tmp_path / "escaped.jpg").exists()


def test_archive_symlinks_and_missing_references_are_rejected(tmp_path: Path) -> None:
    symlink_archive = tmp_path / "symlink.zip"
    info = zipfile.ZipInfo("images/linked.jpg")
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(symlink_archive, "w") as archive:
        archive.writestr(info, "../../outside.jpg")
    with pytest.raises(ArtifactError, match="symlink"):
        prepare_image_cache(symlink_archive, tmp_path / "cache-link", ("images/linked.jpg",))

    good_archive = tmp_path / "missing.zip"
    with zipfile.ZipFile(good_archive, "w") as archive:
        archive.writestr("present.jpg", b"contents")
    with pytest.raises(ArtifactError, match="missing 1 referenced"):
        prepare_image_cache(good_archive, tmp_path / "cache-missing", ("absent.jpg",))


def test_concurrent_cache_preparation_uses_one_complete_generation(
    asset_bundle: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    _, _, archive_path = asset_bundle
    paths = ("images/000/watch.jpg", "images/000/swatch.jpg", "images/000/bottle.jpg")
    cache_root = tmp_path / "cache"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(prepare_image_cache, archive_path, cache_root, paths),
            pool.submit(prepare_image_cache, archive_path, cache_root, paths),
        ]
        results = [future.result() for future in futures]

    assert results[0] == results[1]
    assert all((results[0] / path).is_file() for path in paths)
