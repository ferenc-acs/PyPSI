"""Bitmap loading, mask/sprite compositing, black-contour extraction, and PNG encoding.

Faithfully replicates `UBitmaps.pas` and `TPsiClient.BuildbmActSit` (`UPsiClient.pas`):
- White pixels `(255, 255, 255)` in object `.bmp` files are treated as transparent background
  when compositing onto a `160x160` Situation scene (`Mask` + `Sprite` `cmSrcAnd`/`cmSrcPaint`).
- Pure black pixels `(0, 0, 0)` (`clBlack`) form the contour perceived by `UPercept.Pas`
  and define each 50x50 object's `GravityPoint` center of mass.
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .loader import SituationDef


@dataclass
class SpriteEntry:
    name: str
    rgb: np.ndarray  # (H, W, 3) uint8
    alpha_mask: np.ndarray  # (H, W) bool: True where pixel != pure white (255,255,255)
    black_mask: np.ndarray  # (H, W) uint8: 1 where pixel == pure black (0,0,0), else 0
    gravity: tuple[int, int]  # (gx, gy) center of black pixels
    png_bytes: bytes  # RGBA PNG with white made transparent


class BitmapLibrary:
    """Case-insensitive cache of all `.bmp` sprites and `EEGBitMap.bmp` in `PsiCode/Bitmaps/`."""

    def __init__(self, bitmaps_dir: Path) -> None:
        self.bitmaps_dir = bitmaps_dir
        self._files_by_stem: dict[str, Path] = {}
        self._cache: dict[str, SpriteEntry] = {}
        self._raw_png_cache: dict[str, bytes] = {}

        if self.bitmaps_dir.is_dir():
            for p in self.bitmaps_dir.rglob("*"):
                if p.is_file() and p.suffix.lower() == ".bmp":
                    self._files_by_stem[p.stem.lower()] = p

    def has_bitmap(self, name: str) -> bool:
        return name.strip().lower() in self._files_by_stem

    def get_raw_png(self, name: str) -> bytes | None:
        """Return opaque PNG bytes for non-sprite backgrounds such as `EEGBitMap`."""
        key = name.strip().lower()
        if key in self._raw_png_cache:
            return self._raw_png_cache[key]
        path = self._files_by_stem.get(key)
        if path is None:
            return None
        with Image.open(path) as im:
            rgb_im = im.convert("RGB")
            buf = io.BytesIO()
            rgb_im.save(buf, format="PNG")
            data = buf.getvalue()
        self._raw_png_cache[key] = data
        return data

    def get_sprite(self, name: str) -> SpriteEntry:
        key = name.strip().lower()
        if key in self._cache:
            return self._cache[key]

        path = self._files_by_stem.get(key)
        if path is not None:
            with Image.open(path) as im:
                rgb_im = im.convert("RGB")
                rgb = np.array(rgb_im, dtype=np.uint8)
        else:
            # Fallback 50x50 labeled box matching `BuildBitmap` in `UBitmaps.pas` L154-165
            fallback = Image.new("RGB", (50, 50), (255, 255, 255))
            draw = ImageDraw.Draw(fallback)
            draw.rectangle([1, 1, 48, 48], outline=(0, 0, 0))
            rgb = np.array(fallback, dtype=np.uint8)

        is_white = (rgb[:, :, 0] == 255) & (rgb[:, :, 1] == 255) & (rgb[:, :, 2] == 255)
        alpha_mask = ~is_white
        is_black = (rgb[:, :, 0] == 0) & (rgb[:, :, 1] == 0) & (rgb[:, :, 2] == 0)
        black_mask = is_black.astype(np.uint8)

        ys, xs = np.nonzero(is_black)
        if len(xs) > 0:
            gx = int(round(float(xs.mean())))
            gy = int(round(float(ys.mean())))
        else:
            gx = rgb.shape[1] // 2
            gy = rgb.shape[0] // 2

        rgba = np.zeros((rgb.shape[0], rgb.shape[1], 4), dtype=np.uint8)
        rgba[:, :, :3] = rgb
        rgba[:, :, 3] = np.where(alpha_mask, 255, 0).astype(np.uint8)
        buf = io.BytesIO()
        Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG")

        entry = SpriteEntry(
            name=name,
            rgb=rgb,
            alpha_mask=alpha_mask,
            black_mask=black_mask,
            gravity=(gx, gy),
            png_bytes=buf.getvalue(),
        )
        self._cache[key] = entry
        return entry

    def render_situation_scene(
        self, sit: SituationDef
    ) -> tuple[np.ndarray, np.ndarray, bytes]:
        """Render full `160x160` Situation RGB image, `160x160` binary black-contour array, and PNG bytes.

        Replicates `TPsiClient.BuildbmActSit` (`UPsiClient.pas` L587-715).
        """
        w, h = 160, 160
        im = Image.new("RGB", (w, h), sit.sky_rgb)
        draw = ImageDraw.Draw(im)

        if sit.horizon_points:
            ground_poly = [(0, h - 1), *sit.horizon_points, (w - 1, h - 1)]
            sky_poly = [(0, 0), *sit.horizon_points, (w - 1, 0)]
            draw.polygon(ground_poly, fill=sit.ground_rgb, outline=sit.ground_rgb)
            draw.polygon(sky_poly, fill=sit.sky_rgb, outline=sit.sky_rgb)
        else:
            draw.rectangle([0, h // 2, w - 1, h - 1], fill=sit.ground_rgb)

        canvas = np.array(im, dtype=np.uint8)
        for obj in sit.objects:
            if obj.name == "-":
                continue
            sp = self.get_sprite(obj.name)
            sh, sw = sp.rgb.shape[:2]
            x0 = max(0, obj.x)
            y0 = max(0, obj.y)
            x1 = min(w, obj.x + sw)
            y1 = min(h, obj.y + sh)
            if x1 <= x0 or y1 <= y0:
                continue
            sx0 = x0 - obj.x
            sy0 = y0 - obj.y
            sx1 = sx0 + (x1 - x0)
            sy1 = sy0 + (y1 - y0)

            mask = sp.alpha_mask[sy0:sy1, sx0:sx1]
            sub_canvas = canvas[y0:y1, x0:x1]
            sub_canvas[mask] = sp.rgb[sy0:sy1, sx0:sx1][mask]

        black_contour = (
            (canvas[:, :, 0] == 0)
            & (canvas[:, :, 1] == 0)
            & (canvas[:, :, 2] == 0)
        ).astype(np.uint8)

        buf = io.BytesIO()
        Image.fromarray(canvas, mode="RGB").save(buf, format="PNG")
        return canvas, black_contour, buf.getvalue()

    def get_zoomed_object_contour(self, obj_name: str) -> tuple[np.ndarray, bytes]:
        """Return `50x50` binary black-contour array and PNG bytes for `ActSit` when zoomed onto an object."""
        sp = self.get_sprite(obj_name)
        # Ensure 50x50 bounds matching `PartRect` (0..49, 0..49) in `UStrukturen.Pas` L2692
        h, w = sp.black_mask.shape
        if (h, w) != (50, 50):
            padded = np.zeros((50, 50), dtype=np.uint8)
            ch, cw = min(50, h), min(50, w)
            padded[:ch, :cw] = sp.black_mask[:ch, :cw]
            contour = padded
        else:
            contour = sp.black_mask

        # Opaque white-background PNG for private Action/Percept view
        im_buf = io.BytesIO()
        Image.fromarray(sp.rgb, mode="RGB").save(im_buf, format="PNG")
        return contour, im_buf.getvalue()


def png_to_data_url(png_bytes: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")
