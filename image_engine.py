"""Core image optimization and collage generation engine for EventPhotoStudio."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Callable, Iterable, Sequence
import threading

from PIL import Image, ImageCms, ImageDraw, ImageOps
import pillow_heif

pillow_heif.register_heif_opener()

SUPPORTED_EXTENSIONS = {
    ".heic",
    ".heif",
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".bmp",
    ".tif",
    ".tiff",
}

DEFAULT_MAX_BYTES = 950 * 1024  # 950 KB (safely under 1 MB = 1024 KB)
DEFAULT_MAX_EDGE = 2560

ASPECT_PRESETS: dict[str, tuple[int, int]] = {
    "4:3 Landscape (2400×1800)": (2400, 1800),
    "16:9 Wide (2560×1440)": (2560, 1440),
    "1:1 Square (2048×2048)": (2048, 2048),
    "3:4 Portrait (1800×2400)": (1800, 2400),
}

# Each layout maps to a list of normalized rectangles: (x0, y0, x1, y1) in [0.0, 1.0].
COLLAGE_LAYOUTS: dict[int, dict[str, tuple[str, list[tuple[float, float, float, float]]]]] = {
    2: {
        "2_side_by_side": (
            "Side by Side",
            [(0.0, 0.0, 0.5, 1.0), (0.5, 0.0, 1.0, 1.0)],
        ),
        "2_top_bottom": (
            "Top & Bottom",
            [(0.0, 0.0, 1.0, 0.5), (0.0, 0.5, 1.0, 1.0)],
        ),
    },
    3: {
        "3_left_hero": (
            "1 Left + 2 Right",
            [(0.0, 0.0, 0.55, 1.0), (0.55, 0.0, 1.0, 0.5), (0.55, 0.5, 1.0, 1.0)],
        ),
        "3_top_hero": (
            "1 Top + 2 Bottom",
            [(0.0, 0.0, 1.0, 0.55), (0.0, 0.55, 0.5, 1.0), (0.5, 0.55, 1.0, 1.0)],
        ),
        "3_columns": (
            "3 Columns",
            [(0.0, 0.0, 1 / 3, 1.0), (1 / 3, 0.0, 2 / 3, 1.0), (2 / 3, 0.0, 1.0, 1.0)],
        ),
        "3_rows": (
            "3 Rows",
            [(0.0, 0.0, 1.0, 1 / 3), (0.0, 1 / 3, 1.0, 2 / 3), (0.0, 2 / 3, 1.0, 1.0)],
        ),
    },
    4: {
        "4_grid": (
            "2×2 Grid",
            [
                (0.0, 0.0, 0.5, 0.5),
                (0.5, 0.0, 1.0, 0.5),
                (0.0, 0.5, 0.5, 1.0),
                (0.5, 0.5, 1.0, 1.0),
            ],
        ),
        "4_left_hero": (
            "1 Left + 3 Right",
            [
                (0.0, 0.0, 0.6, 1.0),
                (0.6, 0.0, 1.0, 1 / 3),
                (0.6, 1 / 3, 1.0, 2 / 3),
                (0.6, 2 / 3, 1.0, 1.0),
            ],
        ),
        "4_top_hero": (
            "1 Top + 3 Bottom",
            [
                (0.0, 0.0, 1.0, 0.6),
                (0.0, 0.6, 1 / 3, 1.0),
                (1 / 3, 0.6, 2 / 3, 1.0),
                (2 / 3, 0.6, 1.0, 1.0),
            ],
        ),
    },
}


@dataclass
class PhotoAdjust:
    """Per-photo framing adjustment inside a collage cell."""

    offset_x: float = 0.5  # 0.0 (left edge) .. 0.5 (center) .. 1.0 (right edge)
    offset_y: float = 0.5  # 0.0 (top edge) .. 0.5 (center) .. 1.0 (bottom edge)
    zoom: float = 1.0      # >= 1.0


@dataclass
class OptimizeResult:
    """Result metadata for a single optimized JPEG export."""

    source_path: Path | None
    output_path: Path
    original_bytes: int
    final_bytes: int
    width: int
    height: int
    quality: int


def _convert_icc_to_srgb(img: Image.Image) -> Image.Image:
    """Convert embedded ICC color profile (e.g., iPhone Display P3) to sRGB when possible."""
    icc_bytes = img.info.get("icc_profile")
    if not icc_bytes:
        return img
    try:
        src_profile = ImageCms.ImageCmsProfile(BytesIO(icc_bytes))
        dst_profile = ImageCms.createProfile("sRGB")
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")
        return ImageCms.profileToProfile(img, src_profile, dst_profile, outputMode="RGB")
    except Exception:
        return img


def load_image_rgb(path: Path | str, bg_color: tuple[int, int, int] = (255, 255, 255)) -> Image.Image:
    """Load an image (including HEIC/HEIF), fix EXIF orientation, normalize to sRGB RGB."""
    with Image.open(path) as raw:
        img = ImageOps.exif_transpose(raw)
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            background = Image.new("RGB", rgba.size, bg_color)
            background.paste(rgba, mask=rgba.split()[3])
            return background
        img = _convert_icc_to_srgb(img)
        if img.mode != "RGB":
            img = img.convert("RGB")
        return img.copy()


def resize_max_edge(img: Image.Image, max_edge: int | None) -> Image.Image:
    """Downscale image proportionally so its longest edge is at most max_edge."""
    if not max_edge or max_edge <= 0:
        return img
    w, h = img.size
    longest = max(w, h)
    if longest <= max_edge:
        return img
    scale = max_edge / float(longest)
    new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
    return img.resize(new_size, Image.Resampling.LANCZOS)


def _encode_jpeg_bytes(img: Image.Image, quality: int) -> bytes:
    """Encode an RGB PIL Image into JPEG bytes in memory."""
    buf = BytesIO()
    img.save(
        buf,
        format="JPEG",
        quality=quality,
        optimize=True,
        progressive=True,
        subsampling="4:2:0",
    )
    return buf.getvalue()


def save_jpg_under_limit(
    img: Image.Image,
    output_path: Path | str,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_edge: int | None = DEFAULT_MAX_EDGE,
    min_quality: int = 68,
    max_quality: int = 94,
    original_bytes: int = 0,
    source_path: Path | None = None,
) -> OptimizeResult:
    """Save a PIL RGB image as a high-quality JPEG strictly within max_bytes."""
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    work = img.convert("RGB") if img.mode != "RGB" else img
    work = resize_max_edge(work, max_edge)

    best_bytes: bytes | None = None
    best_quality = min_quality

    # Try downscaling only if even min_quality cannot fit within max_bytes.
    for _ in range(10):
        # Fast path: check max_quality first.
        high_data = _encode_jpeg_bytes(work, max_quality)
        if len(high_data) <= max_bytes:
            best_bytes = high_data
            best_quality = max_quality
            break

        # Check min_quality to see if current dimensions can fit at all.
        low_data = _encode_jpeg_bytes(work, min_quality)
        if len(low_data) <= max_bytes:
            best_bytes = low_data
            best_quality = min_quality
            lo, hi = min_quality + 1, max_quality - 1
            while lo <= hi:
                mid = (lo + hi) // 2
                mid_data = _encode_jpeg_bytes(work, mid)
                if len(mid_data) <= max_bytes:
                    best_bytes = mid_data
                    best_quality = mid
                    lo = mid + 1
                else:
                    hi = mid - 1
            break

        # Dimensions are still too large for min_quality -> downscale by 15%.
        w, h = work.size
        if max(w, h) <= 480:
            best_bytes = low_data
            best_quality = min_quality
            break
        work = work.resize(
            (max(1, int(w * 0.85)), max(1, int(h * 0.85))),
            Image.Resampling.LANCZOS,
        )

    assert best_bytes is not None
    out_path.write_bytes(best_bytes)
    return OptimizeResult(
        source_path=source_path,
        output_path=out_path,
        original_bytes=original_bytes,
        final_bytes=len(best_bytes),
        width=work.width,
        height=work.height,
        quality=best_quality,
    )


def unique_output_path(directory: Path, stem: str, ext: str = ".jpg") -> Path:
    """Return a non-colliding file path in directory."""
    candidate = directory / f"{stem}{ext}"
    if not candidate.exists():
        return candidate
    idx = 1
    while True:
        candidate = directory / f"{stem}_{idx}{ext}"
        if not candidate.exists():
            return candidate
        idx += 1


def collect_images_in_folder(folder: Path | str, recursive: bool = False) -> list[Path]:
    """Collect supported image files from a folder sorted by name."""
    root = Path(folder)
    iterator: Iterable[Path] = root.rglob("*") if recursive else root.iterdir()
    files = [
        p for p in iterator if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    return sorted(files, key=lambda p: p.name.lower())


def optimize_batch(
    files: Sequence[Path],
    output_dir: Path | str,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_edge: int | None = DEFAULT_MAX_EDGE,
    overwrite: bool = False,
    cancel_event: threading.Event | None = None,
    progress_cb: Callable[[int, int, Path, OptimizeResult | Exception], None] | None = None,
) -> list[OptimizeResult]:
    """Optimize a sequence of image files into JPEGs under max_bytes."""
    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    results: list[OptimizeResult] = []
    total = len(files)

    for idx, src in enumerate(files, start=1):
        if cancel_event and cancel_event.is_set():
            break
        try:
            orig_size = src.stat().st_size
            img = load_image_rgb(src)
            if overwrite:
                dest = out_root / f"{src.stem}.jpg"
            else:
                dest = unique_output_path(out_root, src.stem, ".jpg")
            res = save_jpg_under_limit(
                img,
                dest,
                max_bytes=max_bytes,
                max_edge=max_edge,
                original_bytes=orig_size,
                source_path=src,
            )
            results.append(res)
            if progress_cb:
                progress_cb(idx, total, src, res)
        except Exception as exc:
            if progress_cb:
                progress_cb(idx, total, src, exc)

    return results


def _apply_rounded_corners(img: Image.Image, radius: int) -> Image.Image:
    """Return an RGBA image with anti-aliased rounded corners."""
    if radius <= 0:
        return img.convert("RGBA")
    w, h = img.size
    safe_r = min(radius, w // 2, h // 2)
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, w, h), radius=safe_r, fill=255)
    rgba = img.convert("RGBA")
    rgba.putalpha(mask)
    return rgba


def fit_image_with_adjust(
    img: Image.Image,
    target_size: tuple[int, int],
    adjust: PhotoAdjust | None = None,
) -> Image.Image:
    """Crop and resize img to fill target_size using normalized pan (0..1) and zoom (>=1)."""
    cell_w, cell_h = target_size
    if adjust is None or (
        abs(adjust.zoom - 1.0) < 1e-4
        and abs(adjust.offset_x - 0.5) < 1e-4
        and abs(adjust.offset_y - 0.5) < 1e-4
    ):
        return ImageOps.fit(img, (cell_w, cell_h), method=Image.Resampling.LANCZOS)

    src_w, src_h = img.size
    zoom = max(1.0, float(adjust.zoom))
    ox = min(1.0, max(0.0, float(adjust.offset_x)))
    oy = min(1.0, max(0.0, float(adjust.offset_y)))

    base_scale = max(cell_w / float(src_w), cell_h / float(src_h))
    scale = base_scale * zoom

    crop_w = min(float(src_w), cell_w / scale)
    crop_h = min(float(src_h), cell_h / scale)
    max_dx = max(0.0, src_w - crop_w)
    max_dy = max(0.0, src_h - crop_h)

    left = ox * max_dx
    top = oy * max_dy
    cropped = img.crop((left, top, left + crop_w, top + crop_h))
    return cropped.resize((cell_w, cell_h), Image.Resampling.LANCZOS)


def get_collage_cell_rects(
    count: int,
    layout_key: str,
    canvas_size: tuple[int, int],
    gap: int,
) -> list[tuple[int, int, int, int]]:
    """Compute pixel (x0, y0, x1, y1) rectangles for each photo cell in a collage."""
    if count not in COLLAGE_LAYOUTS:
        raise ValueError("Collage requires 2, 3, or 4 photos.")
    layouts_for_count = COLLAGE_LAYOUTS[count]
    if layout_key not in layouts_for_count:
        layout_key = next(iter(layouts_for_count))
    _, rects = layouts_for_count[layout_key]

    canvas_w, canvas_h = canvas_size
    inner_w = max(100, canvas_w - gap)
    inner_h = max(100, canvas_h - gap)
    half_gap = gap / 2.0

    pixel_rects: list[tuple[int, int, int, int]] = []
    for nx0, ny0, nx1, ny1 in rects:
        x0 = int(round(half_gap + nx0 * inner_w + half_gap))
        y0 = int(round(half_gap + ny0 * inner_h + half_gap))
        x1 = int(round(half_gap + nx1 * inner_w - half_gap))
        y1 = int(round(half_gap + ny1 * inner_h - half_gap))
        pixel_rects.append((x0, y0, max(x0 + 10, x1), max(y0 + 10, y1)))
    return pixel_rects


def render_collage(
    photo_paths: Sequence[Path | str],
    layout_key: str,
    canvas_size: tuple[int, int] = (2400, 1800),
    gap: int = 24,
    bg_color: tuple[int, int, int] = (255, 255, 255),
    corner_radius: int = 0,
    loaded_images: Sequence[Image.Image] | None = None,
    adjustments: Sequence[PhotoAdjust] | None = None,
) -> Image.Image:
    """Render a 2, 3, or 4 photo collage into an RGB PIL Image."""
    count = len(photo_paths)
    pixel_rects = get_collage_cell_rects(count, layout_key, canvas_size, gap)
    canvas = Image.new("RGB", canvas_size, bg_color)

    for i, (x0, y0, x1, y1) in enumerate(pixel_rects):
        cell_w = x1 - x0
        cell_h = y1 - y0

        src_img = loaded_images[i] if loaded_images is not None else load_image_rgb(photo_paths[i])
        adj = adjustments[i] if adjustments is not None and i < len(adjustments) else None
        fitted = fit_image_with_adjust(src_img, (cell_w, cell_h), adj)

        if corner_radius > 0:
            rounded = _apply_rounded_corners(fitted, corner_radius)
            canvas.paste(rounded, (x0, y0), rounded)
        else:
            canvas.paste(fitted, (x0, y0))

    return canvas
