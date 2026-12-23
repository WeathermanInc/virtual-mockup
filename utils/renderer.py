"""Image composition and centimetre-accurate panel mapping for Weatherman mockups.

Coordinate source of truth: assets/catalog/catalog.json
Artwork bound (worksheet standard): 21.6 cm wide × 10 cm tall.
"""

from __future__ import annotations

import math
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps
from PIL.Image import composite as image_composite

from .catalog import fabric_rgb_map, product_specs

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = ROOT / "assets" / "templates"
BACKPACK_DIR = TEMPLATE_DIR / "official" / "backpack"
BACKPACK_PHOTO_MASK = BACKPACK_DIR / "backpack_mask.png"
BACKPACK_LINEART_MASK = BACKPACK_DIR / "backpack_lineart_mask.png"
# Native on-model front photos (Shopify CDN) — skip runtime fabric tint when present.
BACKPACK_FRONT_BASE = BACKPACK_DIR / "backpack_front_base.png"
BACKPACK_FRONT_SAGE = BACKPACK_DIR / "backpack_front_sage.png"
BACKPACK_FRONT_STEEL = BACKPACK_DIR / "backpack_front_steelblue.png"
# Paula Venture Dry Pack v2 production sheets (vector PDF, Options #1–#9).
BACKPACK_V2_PDF_CANDIDATES = (
    ROOT / "Proper Brands x WM Umbrella 2026 Mockup Designs v2.pdf",
    BACKPACK_DIR / "Proper Brands x WM Umbrella 2026 Mockup Designs v2.pdf",
    TEMPLATE_DIR / "Proper Brands x WM Umbrella 2026 Mockup Designs v2.pdf",
)
# Paula Trek All-Weather Hat worksheets (Side / Front × Navy / Sage / Bone).
HAT_PDF_CANDIDATES = (
    ROOT / "Hats-Mockups.pdf",
    TEMPLATE_DIR / "Hats-Mockups.pdf",
    TEMPLATE_DIR / "official" / "hat" / "Hats-Mockups.pdf",
)
# Paula Stride Pullover Poncho worksheets (Front / Back × Navy / Sage / Bone / Chocolate).
PONCHO_PDF_CANDIDATES = (
    ROOT / "Ponchos-Mockups.pdf",
    TEMPLATE_DIR / "Ponchos-Mockups.pdf",
    TEMPLATE_DIR / "official" / "poncho" / "Ponchos-Mockups.pdf",
)
# Paula Sun Shirt worksheets (HS01 / BS01 × fabric colorways).
SUN_SHIRT_PDF_CANDIDATES = (
    ROOT / "Sun-Shirts-Mockups.pdf",
    TEMPLATE_DIR / "Sun-Shirts-Mockups.pdf",
    TEMPLATE_DIR / "official" / "sun_shirt" / "Sun-Shirts-Mockups.pdf",
)
# Optional JPEG sidecars (smaller Cloud checkout / lower peak RAM).
BACKPACK_FRONT_SAGE_JPG = BACKPACK_DIR / "backpack_front_sage.jpg"
BACKPACK_FRONT_STEEL_JPG = BACKPACK_DIR / "backpack_front_steelblue.jpg"
# Worksheet Front View photo frame on page-1.png (pixels @ 144 DPI).
BACKPACK_FRONT_BOX = (457, 1181, 1664, 1702)  # x, y, w, h
# Artwork callout plate @ 144 DPI — full dark preview square incl. top/bottom bands.
BACKPACK_ARTWORK_BOX = (2378, 1260, 1228, 1485)  # x, y, w, h

# Front-view photo logo overlay slots per placement × colorway (72 DPI PDF points).
# upper_center: Options #1–#3 · 13.3 × 3.7 cm
# center: Options #4–#6 · 13.3 × 3.7 cm (dead-center front panel)
# lower_right_center: Options #7–#9 · 7.2 × 2.0 cm (adjacent to Weatherman mark)
BACKPACK_FRONT_OVERLAYS: dict[str, dict[str, dict[str, Any]]] = {
    "upper_center": {
        "sage": {
            "box": (525.0, 880.0, 190.0, 54.0),
            "cover": (400.0, 780.0, 400.0, 260.0),
            "erase": "photo",
            "rotate": 2.5,
        },
        "steel": {
            "box": (448.0, 805.0, 190.0, 54.0),
            "cover": (380.0, 720.0, 400.0, 260.0),
            "erase": "photo",
            "rotate": -4.0,
        },
        "black": {
            "box": (595.0, 833.0, 198.0, 56.0),
            "cover": (420.0, 750.0, 400.0, 260.0),
            "erase": "photo",
            "rotate": -7.0,
        },
    },
    "center": {
        "sage": {
            "box": (525.0, 1045.0, 190.0, 54.0),
            "cover": (400.0, 940.0, 400.0, 280.0),
            "erase": "photo",
            "rotate": 2.5,
        },
        "steel": {
            "box": (448.0, 970.0, 190.0, 54.0),
            "cover": (380.0, 870.0, 400.0, 280.0),
            "erase": "photo",
            "rotate": -4.0,
        },
        "black": {
            "box": (595.0, 1020.0, 198.0, 56.0),
            "cover": (420.0, 920.0, 400.0, 280.0),
            "erase": "photo",
            "rotate": -7.0,
        },
    },
    "lower_right_center": {
        "sage": {
            "box": (620.0, 1195.0, 108.0, 30.0),
            "cover": (560.0, 1165.0, 220.0, 90.0),
            "erase": "photo",
            "rotate": 1.5,
        },
        "steel": {
            "box": (600.0, 1185.0, 108.0, 30.0),
            "cover": (540.0, 1155.0, 220.0, 90.0),
            "erase": "photo",
            "rotate": -4.0,
        },
        "black": {
            "box": (680.0, 1195.0, 115.0, 32.0),
            "cover": (610.0, 1165.0, 220.0, 90.0),
            "erase": "photo",
            "rotate": -9.5,
        },
    },
}

# Graphic Sample line-art stamp anchors (PDF points) — single source of truth
# for Venture Dry Pack logo placement. Front View photo stamps are derived from
# these boxes via ``map_backpack_gs_box_to_front``.
BACKPACK_DRAW_CENTERS: dict[str, tuple[float, float]] = {
    # Upper body panel below top zipper (clear of handle / zipper seam).
    "upper_center": (1041.5, 2220.0),
    # Dead-center of the front panel (Paula Options #4–#6).
    "center": (1041.5, 2430.0),
    # Lower-right pocket center (Paula Options #7–#9 measured Proper).
    "lower_right_center": (1137.5, 2809.0),
}

# Paula v2 PDF vector path — stamp anchors (72 DPI PDF points).
# upper_center sits in the upper body panel under the zipper (~y1960); Paula's
# baked Option #1 mark (~y2283) is wiped separately before stamping.
BACKPACK_PDF_DRAW_CENTERS: dict[str, tuple[float, float]] = {
    # Upper body panel — clear of handle and zipper seam.
    "upper_center": (1041.5, 2220.0),
    "center": (1041.5, 2430.0),
    # Lower-right pocket — Paula Options #7–#9 Proper letter bbox center.
    "lower_right_center": (1137.5, 2809.0),
}

# Paula's baked Graphic Sample marks to wipe before stamping (x, y, w, h).
# Measured from white letter path unions on Options #1 / #4 / #7 (+ pad).
BACKPACK_PDF_BAKED_GS_COVERS: dict[str, tuple[float, float, float, float]] = {
    "upper_center": (868.0, 2228.0, 352.0, 110.0),
    "center": (868.0, 2375.0, 352.0, 110.0),
    "lower_right_center": (1040.0, 2775.0, 196.0, 68.0),
}

# Weatherman brand mark on the flat vector (bottom-left) — cleared as a ghost.
# Icon ~x766–798, word ~x803–913, y~2810–2843 (avoid mesh pocket left of ~750).
BACKPACK_PDF_WEATHERMAN_COVER: tuple[float, float, float, float] = (
    755.0,
    2800.0,
    170.0,
    50.0,
)

# Front photo transform anchors (PDF pts). Graphic Sample draw boxes are the
# placement source of truth; these upper-center Proper badges calibrate how that
# GS artwork maps onto each lifestyle photo (origin + size). Other placements
# inherit identical relative offsets via ``_BACKPACK_GS_TO_FRONT_POS_SCALE``.
# ``rotate`` = Proper panel tilt (PIL CCW°). Fit GS-aspect first, then tilt with
# expand — do NOT fit_inside_box after (that shrunk wide marks ~2.5×).
# ``x_nudge`` = extra left (−) / right (+) shift after center-anchoring so the
# tilted mark sits on the visible panel midline (photo is foreshortened vs GS).
_BACKPACK_GS_TO_FRONT_POS_SCALE = (0.26, 0.343)

BACKPACK_PDF_FRONT_OVERLAYS: dict[str, dict[str, dict[str, Any]]] = {
    "upper_center": {
        "black": {
            "box": (567.0, 895.0, 260.0, 85.0),
            "cover": (547.0, 875.0, 300.0, 120.0),
            "erase": "photo",
            # Micro CCW ease so the baseline tracks the upper seam slope.
            "rotate": -15.0,
            "rotate_after_fit": True,
            "fit_pad": 0.26,
            # Compact GS 3.7 cm weight on the lifestyle photo.
            "stamp_scale": 0.48,
            # NOTE: upper_center uses the explicit-box path — x/y_nudge apply there.
            "x_nudge": -12.0,
            "y_nudge": -62.0,
        },
        "steel": {
            "box": (577.0, 897.0, 260.0, 85.0),
            # Tighter cover — oversized heal plates spilled past the Steel bag edge.
            "cover": (565.0, 885.0, 280.0, 100.0),
            "erase": "photo",
            "rotate": -15.0,
            "rotate_after_fit": True,
            "fit_pad": 0.26,
            "stamp_scale": 0.48,
            "x_nudge": -12.0,
            "y_nudge": -62.0,
        },
        "sage": {
            "box": (552.0, 888.0, 270.0, 90.0),
            "cover": (532.0, 868.0, 310.0, 125.0),
            "erase": "photo",
            "rotate": -15.0,
            "rotate_after_fit": True,
            "fit_pad": 0.26,
            "stamp_scale": 0.48,
            "x_nudge": -2.0,
            "y_nudge": -62.0,
        },
    },
    # Center freezes the prior good midline + scale.
    "center": {
        "black": {"rotate": -14.5, "x_nudge": -48.0, "stamp_scale": 0.72},
        "steel": {"rotate": -14.5, "x_nudge": -48.0, "stamp_scale": 0.72},
        "sage": {"rotate": -14.5, "x_nudge": -36.0, "stamp_scale": 0.72},
    },
    # Lower-right uses measured Proper pocket boxes (not GS pos-scale) so the
    # client stamp lands on the pocket and replaces Paula's baked mark once.
    # Panel tilt matches the lifestyle photo slope; size/X stay as calibrated.
    "lower_right_center": {
        "black": {
            "box": (640.0, 1168.0, 155.0, 52.0),
            "cover": (600.0, 1148.0, 220.0, 85.0),
            "erase": "photo",
            "rotate": -13.0,
            "rotate_after_fit": True,
            "fit_pad": 0.12,
            "stamp_scale": 0.72,
            "x_nudge": -36.0,
        },
        "steel": {
            "box": (625.0, 1163.0, 155.0, 52.0),
            "cover": (590.0, 1143.0, 220.0, 85.0),
            "erase": "photo",
            "rotate": -15.0,
            "rotate_after_fit": True,
            "fit_pad": 0.12,
            "stamp_scale": 0.72,
            "x_nudge": -36.0,
        },
        "sage": {
            "box": (625.0, 1163.0, 155.0, 52.0),
            "cover": (590.0, 1143.0, 220.0, 85.0),
            "erase": "photo",
            "rotate": -15.0,
            "rotate_after_fit": True,
            "fit_pad": 0.12,
            "stamp_scale": 0.72,
            "x_nudge": -32.0,
        },
    },
}

# Paula v2 dimension arrow + label anchors (PDF points) per placement.
# h_line / v_line are hairline segments; value/caption boxes are tight text wipes.
BACKPACK_DIM_LAYOUTS: dict[str, dict[str, Any]] = {
    "upper_center": {
        "h_line": (885.7, 3016.1, 1197.3, 3016.1),
        "v_line": (1495.2, 2182.0, 1495.2, 2258.0),
        "width_value": (986.7, 2960.3, 110.0, 44.2),
        "width_caption": (948.0, 3023.2, 190.0, 36.0),
        "height_value": (1439.7, 2172.0, 44.2, 96.3),
        "height_caption": (1508.6, 2128.0, 36.0, 184.3),
    },
    "center": {
        "h_line": (885.7, 3016.1, 1197.3, 3016.1),
        "v_line": (1495.2, 2384.1, 1495.2, 2460.5),
        "width_value": (986.7, 2960.3, 110.0, 44.2),
        "width_caption": (948.0, 3023.2, 190.0, 36.0),
        "height_value": (1439.7, 2374.0, 44.2, 96.3),
        "height_caption": (1508.6, 2330.0, 36.0, 184.3),
    },
    "lower_right_center": {
        "h_line": (1056.7, 3008.1, 1215.6, 3008.1),
        "v_line": (1500.2, 2792.2, 1500.2, 2826.0),
        "width_value": (1088.6, 2952.3, 95.0, 44.2),
        "width_caption": (1048.0, 3015.2, 180.0, 36.0),
        "height_value": (1444.7, 2773.4, 44.2, 72.0),
        "height_caption": (1513.6, 2717.0, 36.0, 184.0),
    },
}

NAVY = (38, 45, 101)
HEADER_BG = (246, 245, 243)
WHITE = (255, 255, 255)
PANTONE_WHITE_C = (255, 255, 255)
PANTONE_BLACK_C = (45, 41, 38)
# Pure print fills for backpack Front View in-place recolor (sheet proofing).
LOGO_FILL_BLACK = (0, 0, 0)  # #000000
LOGO_FILL_WHITE = (255, 255, 255)  # #FFFFFF

def refresh_fabric_colors() -> dict[str, tuple[int, int, int]]:
    """Reload fabric RGB map from catalog.json (clears catalog LRU cache)."""
    from utils.catalog import load_catalog

    load_catalog.cache_clear()
    global FABRIC_COLORS, PRODUCT_CATALOG
    FABRIC_COLORS = fabric_rgb_map()
    PRODUCT_CATALOG = product_specs()
    return FABRIC_COLORS


FABRIC_COLORS: dict[str, tuple[int, int, int]] = fabric_rgb_map()
PRODUCT_CATALOG: dict[str, dict[str, Any]] = product_specs()

_FONT_CANDIDATES = (
    ROOT / "assets" / "fonts",
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/usr/share/fonts/liberation"),
    Path("/usr/share/fonts/truetype/liberation2"),
)
_FONT_DIR = next((p for p in _FONT_CANDIDATES if (p / "LiberationSans-Regular.ttf").exists()), _FONT_CANDIDATES[0])


def _font(kind: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    names = {
        "sans": "LiberationSans-Regular.ttf",
        "sans-bold": "LiberationSans-Bold.ttf",
        "serif": "LiberationSerif-Regular.ttf",
        "serif-bold": "LiberationSerif-Bold.ttf",
    }
    path = _FONT_DIR / names.get(kind, names["sans"])
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        return ImageFont.load_default()


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def shade_color(rgb: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return tuple(int(max(0, min(255, c * factor))) for c in rgb)  # type: ignore[return-value]


def _alpha_over(bg: np.ndarray, fg: np.ndarray) -> np.ndarray:
    bg_f = bg.astype(np.float32) / 255.0
    fg_f = fg.astype(np.float32) / 255.0
    a = fg_f[:, :, 3:4]
    out_rgb = fg_f[:, :, :3] * a + bg_f[:, :, :3] * (1.0 - a)
    out_a = a + bg_f[:, :, 3:4] * (1.0 - a)
    out = np.concatenate([out_rgb, out_a], axis=2)
    return np.clip(out * 255.0, 0, 255).astype(np.uint8)


def warp_to_quad(overlay: Image.Image, canvas_size: tuple[int, int], quad) -> Image.Image:
    """Project an image onto a destination quadrilateral (TL, TR, BR, BL)."""
    ov = np.array(overlay.convert("RGBA"))
    src_h, src_w = ov.shape[:2]
    src = np.float32([[0, 0], [src_w, 0], [src_w, src_h], [0, src_h]])
    dst = np.float32(quad)
    matrix = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(
        ov,
        matrix,
        canvas_size,
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    return Image.fromarray(warped)


def composite(base: Image.Image, overlay: Image.Image, xy: tuple[int, int] = (0, 0)) -> Image.Image:
    out = base.convert("RGBA")
    ov = overlay.convert("RGBA")
    if xy == (0, 0) and ov.size == out.size:
        merged = _alpha_over(np.array(out), np.array(ov))
        return Image.fromarray(merged)
    layer = Image.new("RGBA", out.size, (0, 0, 0, 0))
    layer.paste(ov, xy, ov)
    return Image.alpha_composite(out, layer)


@dataclass
class JobSpec:
    client: str
    panel_config: str = "Standard 1 Panel"
    panel_count: int = 1
    product_keys: list[str] = field(default_factory=lambda: ["walk"])
    family: str = "umbrella"
    fabric_name: str = "Black (NRF 001)"
    logo_color_name: str = "Pantone White C"
    request_date: str = ""
    last_update: str = ""
    project_owner: str = "PB"
    print_order: str = ""
    year: int = 2026
    knockout_white: bool = True
    knockout_mode: str = "white"
    # Umbrella Paula sheet: auto | max_width | ideal_height
    logo_fit_mode: str = "auto"
    # Optional custom sleeve logo + Page 2 Sleeve Design spec sheet (Umbrella only).
    include_sleeve: bool = False

    def resolved_knockout(self) -> str:
        mode = str(self.knockout_mode or "none")
        if mode in {"white", "black", "none"}:
            return mode
        return "white" if self.knockout_white else "none"

    @property
    def fabric_rgb(self) -> tuple[int, int, int]:
        from utils.catalog import resolve_fabric_rgb

        return resolve_fabric_rgb(self.fabric_name) or FABRIC_COLORS.get(
            "Black (NRF 001)", (30, 30, 30)
        )

    @property
    def logo_rgb(self) -> tuple[int, int, int]:
        from utils.catalog import logo_color_rgb
        return logo_color_rgb(self.logo_color_name)

    @property
    def logo_hex(self) -> str:
        r, g, b = self.logo_rgb
        return f"#{r:02X}{g:02X}{b:02X}"

    @property
    def client_label(self) -> str:
        if self.family == "backpack":
            return f"{self.client} ({self.panel_config or 'Upper center'})"
        return f"{self.client} ({self.panel_config})"

    def logo_panels(self, n_canopy: int = 8) -> list[int]:
        """Panel indices that receive the client mark. Index 0 faces the camera."""
        count = max(1, min(int(self.panel_count), n_canopy))
        if count == 1:
            return [0]
        if count == 2:
            return [0, 4]
        if count == 4:
            return [0, 2, 4, 6]
        return list(range(n_canopy))


class MockupRenderer:
    """Compose Front / Top / Sleeve / Flat Pattern views from centimetre maps."""

    def __init__(self, px_per_cm: float = 20.0) -> None:
        self.px_per_cm = float(px_per_cm)
        TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)

    def cm(self, value: float) -> int:
        return max(1, int(round(value * self.px_per_cm)))

    # ------------------------------------------------------------------ logo
    def prepare_logo(
        self,
        logo: Image.Image,
        knockout: bool | str = True,
        fill_rgb: tuple[int, int, int] | None = None,
        *,
        hard_edge: bool = False,
    ) -> Image.Image:
        """Isolate the mark and fill it with White C, Black C, or a given print color.

        White artwork (Pantone White C / knockout white) is forced to pure ``#FFFFFF``
        using the alpha channel only — no luminance recolor or blend filters that
        can edge-bleed or tint white client SVGs.

        ``hard_edge`` drops soft SVG AA fringe (hat photo stamps) so white ink
        does not read as a spray/halo on dark fabric.
        """
        img = logo.convert("RGBA")
        if knockout is True:
            mode = "white"
        elif knockout is False:
            mode = "none"
        else:
            mode = str(knockout or "none")
        if fill_rgb is None and mode not in {"white", "black"}:
            if hard_edge:
                return self._harden_mark_alpha(img)
            return img

        arr = np.array(img)
        rgb = arr[:, :, :3].astype(np.float32)
        alpha = arr[:, :, 3].astype(np.float32) / 255.0
        opaque = alpha > (0.35 if hard_edge else 0.08)
        if not np.any(opaque):
            return img

        fill = fill_rgb or (PANTONE_WHITE_C if mode == "white" else PANTONE_BLACK_C)

        # Explicit print-color choice (White / Black / Pantone C): force every
        # opaque pixel to that ink via alpha. Luminance ink-picking left mid-tone
        # PDFs / already-white SVGs looking unchanged when users picked Black.
        if fill_rgb is not None:
            ink = self._drop_border_background(opaque)
            out = np.zeros_like(arr)
            out[:, :, 0] = int(fill[0])
            out[:, :, 1] = int(fill[1])
            out[:, :, 2] = int(fill[2])
            if hard_edge:
                out[:, :, 3] = np.where(ink & (alpha >= 0.40), 255, 0).astype(np.uint8)
            else:
                hard = np.where(ink & (alpha >= 0.28), 255.0, 0.0)
                soft = np.where(
                    ink & (alpha >= 0.08) & (alpha < 0.28), alpha * 255.0, 0.0
                )
                out[:, :, 3] = np.clip(np.maximum(hard, soft), 0, 255).astype(np.uint8)
            prepared = Image.fromarray(out)
            bbox = prepared.getchannel("A").getbbox()
            return prepared.crop(bbox) if bbox else prepared

        want_white = mode == "white"
        if want_white:
            # Pure white ink from alpha — preserve crisp white client art as-is.
            # Harden soft SVG anti-alias so edges do not read as a gray ghost on dark fabric.
            ink = self._drop_border_background(opaque)
            out = np.zeros_like(arr)
            out[:, :, 0] = 255
            out[:, :, 1] = 255
            out[:, :, 2] = 255
            if hard_edge:
                # Binary alpha — no soft fringe / white spray on navy hat photos.
                out[:, :, 3] = np.where(ink & (alpha >= 0.40), 255, 0).astype(np.uint8)
            else:
                hard = np.where(ink & (alpha >= 0.28), 255.0, 0.0)
                soft = np.where(ink & (alpha >= 0.08) & (alpha < 0.28), alpha * 255.0, 0.0)
                out[:, :, 3] = np.clip(np.maximum(hard, soft), 0, 255).astype(np.uint8)
            prepared = Image.fromarray(out)
            bbox = prepared.getchannel("A").getbbox()
            return prepared.crop(bbox) if bbox else prepared

        lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
        bright = opaque & (lum >= 155)
        dark = opaque & (lum <= 95)
        n_opaque = max(int(opaque.sum()), 1)
        bright_ratio = float(bright.sum()) / n_opaque
        if bright.any() and dark.any():
            ink = bright if bright_ratio < 0.55 else dark
        elif dark.any() and not bright.any():
            ink = dark
        else:
            ink = bright if bright.any() else opaque

        ink = self._drop_border_background(ink)

        out = np.zeros_like(arr)
        out[:, :, 0] = int(fill[0])
        out[:, :, 1] = int(fill[1])
        out[:, :, 2] = int(fill[2])
        if hard_edge:
            out[:, :, 3] = np.where(ink & (alpha >= 0.40), 255, 0).astype(np.uint8)
        else:
            out[:, :, 3] = np.clip(np.where(ink, alpha, 0.0) * 255.0, 0, 255).astype(
                np.uint8
            )
        prepared = Image.fromarray(out)
        bbox = prepared.getchannel("A").getbbox()
        return prepared.crop(bbox) if bbox else prepared

    @staticmethod
    def _harden_mark_alpha(logo: Image.Image, threshold: int = 140) -> Image.Image:
        """Binary-ize alpha so soft AA cannot spray onto dark fabric."""
        img = logo.convert("RGBA")
        arr = np.array(img)
        arr[:, :, 3] = np.where(arr[:, :, 3] < int(threshold), 0, 255).astype(np.uint8)
        out = Image.fromarray(arr, "RGBA")
        bbox = out.getchannel("A").getbbox()
        return out.crop(bbox) if bbox else out

    @staticmethod
    def _drop_border_background(ink: np.ndarray) -> np.ndarray:
        """Drop large edge-touching plates (uploaded backdrops), keep letterforms.

        Perimeter glyphs often touch the canvas after a tight alpha crop. Older
        logic dropped every edge-touching CC and kept only the largest — that
        erased thin letters (e.g. the ``y`` in Dynamic) from client wordmarks.
        """
        mask = ink.astype(np.uint8) * 255
        if mask.max() == 0:
            return ink
        n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        if n <= 1:
            return ink
        height, width = mask.shape
        total_area = max(int(stats[1:, cv2.CC_STAT_AREA].sum()), 1)
        keep = np.zeros(n, dtype=bool)
        for idx in range(1, n):
            x = int(stats[idx, cv2.CC_STAT_LEFT])
            y = int(stats[idx, cv2.CC_STAT_TOP])
            w = int(stats[idx, cv2.CC_STAT_WIDTH])
            h = int(stats[idx, cv2.CC_STAT_HEIGHT])
            area = int(stats[idx, cv2.CC_STAT_AREA])
            touches_edge = x <= 0 or y <= 0 or x + w >= width or y + h >= height
            if not touches_edge:
                keep[idx] = True
                continue
            # Large full-bleed plate vs small glyph that merely kisses the crop.
            plate = area >= max(int(total_area * 0.22), 2500) and (
                w >= int(width * 0.55) or h >= int(height * 0.55)
            )
            if not plate:
                keep[idx] = True
        if not keep[1:].any():
            largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
            keep[largest] = True
        trimmed = np.zeros_like(ink, dtype=bool)
        for idx in range(1, n):
            if keep[idx]:
                trimmed |= labels == idx
        return trimmed

    def _fit_logo(self, logo: Image.Image, max_w: int, max_h: int) -> Image.Image:
        """Uniform fit: scale = min(max_w/w, max_h/h). Never stretches glyphs."""
        return fit_logo_uniform(logo, max_w, max_h)

    # ---------------------------------------------------- backpack fabric tint
    def recolor_backpack_page(
        self,
        page: Image.Image,
        fabric_rgb: tuple[int, int, int],
        fabric_name: str | None = None,
    ) -> Image.Image | None:
        """Apply Venture Dry Pack colorway to the worksheet page.

        Sage / Steel Blue paste native on-model photos with **no** front-view
        multiply/composite tint. Line-art schematic fills still shift to the
        active fabric RGB (Graphic Sample Option #1). Front photo + Artwork
        callout are punched out of that mask so the lifestyle plate and swatch
        stay clean.

        Returns ``None`` if nothing could be applied so the caller can fall back.
        """
        black = FABRIC_COLORS.get("Black (NRF 001)", (30, 30, 30))
        try:
            out = page.convert("RGBA")
            applied = False
            native_front = _uses_native_front(fabric_name, fabric_rgb)

            # Line-art body → continuous fabric (Graphic Sample #1).
            # Punch front photo + Artwork so tint never washes those plates or UI chrome.
            line = _load_alpha_mask(BACKPACK_LINEART_MASK, out.size)
            if line is not None:
                line = _punch_mask_rect(line, BACKPACK_FRONT_BOX)
                line = _punch_mask_rect(line, BACKPACK_ARTWORK_BOX)
                out = tint_with_alpha_mask(out, fabric_rgb, line, mode="flat")
                applied = True
                del line

            if native_front:
                # Raw local SKU photo — no multiply / composite / photo-mask tint.
                photo = get_base_mockup_image(fabric_name or "")
                out = _paste_backpack_front_photo(out, photo, color_hint=fabric_name)
                applied = True
            elif fabric_rgb != black:
                photo_mask = _load_alpha_mask(BACKPACK_PHOTO_MASK, out.size, feather=True)
                if photo_mask is not None:
                    out = tint_with_alpha_mask(out, fabric_rgb, photo_mask, mode="photo")
                    applied = True
                    del photo_mask

            return out if applied else (page if fabric_rgb == black else None)
        except Exception:
            print("Renderer Error:", traceback.format_exc(), flush=True)
            return page

    def solid_artwork_panel(
        self,
        size: tuple[int, int],
        bg_rgb: tuple[int, int, int] = (244, 244, 245),
        border_rgb: tuple[int, int, int] | None = (226, 232, 240),
    ) -> Image.Image:
        """Standalone Artwork container; bg/border follow active fabric (or caller)."""
        w, h = max(1, int(size[0])), max(1, int(size[1]))
        color = tuple(int(v) for v in bg_rgb) + (255,)
        panel = Image.new("RGBA", (w, h), color)
        if border_rgb:
            draw = ImageDraw.Draw(panel)
            b_color = tuple(int(v) for v in border_rgb) + (255,)
            draw.rectangle((0, 0, w - 1, h - 1), outline=b_color, width=2)
        return panel

    def get_backpack_front_slot(
        self,
        fabric_name: str | None,
        placement: str | None = None,
    ) -> dict[str, Any]:
        """Return the calibrated Front View photo logo slot for placement × colorway."""
        return get_backpack_front_slot(fabric_name, placement)

    # ----------------------------------------------------------- WM brand mark
    def weatherman_mark(self, size: int, fill: tuple[int, int, int] = WHITE, bg=NAVY) -> Image.Image:
        """Official 2×2 solid canopy cups in a navy circle (not the four-ring clover)."""
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        pad = size * 0.02
        draw.ellipse((pad, pad, size - 1 - pad, size - 1 - pad), fill=bg + (255,))
        grid = size * 0.44
        gap = max(2.0, size * 0.04)
        cell = (grid - gap) / 2
        origin = (size - grid) / 2
        ink = fill + (255,)
        for col in range(2):
            for row in range(2):
                x0 = origin + col * (cell + gap)
                y0 = origin + row * (cell + gap)
                x1 = x0 + cell
                y1 = y0 + cell
                radius = cell / 2
                if row == 0:
                    draw.rectangle((x0, y0, x1, y0 + radius + 1), fill=ink)
                    draw.ellipse((x0, y1 - 2 * radius, x1, y1), fill=ink)
                else:
                    draw.ellipse((x0, y0, x1, y0 + 2 * radius), fill=ink)
                    draw.rectangle((x0, y1 - radius - 1, x1, y1), fill=ink)
        return img

    # ---------------------------------------------------------- panel geometry
    def panel_polygon(self, product_key: str) -> list[tuple[int, int]]:
        spec = PRODUCT_CATALOG[product_key]["panel"]
        h = self.cm(spec["height_cm"])
        bottom = self.cm(spec["bottom_cm"])
        top = self.cm(spec["top_cm"])
        if spec["shape"] == "triangle" or top <= 1:
            return [(bottom // 2, 0), (bottom, h), (0, h)]
        inset = (bottom - top) // 2
        return [(inset, 0), (inset + top, 0), (bottom, h), (0, h)]

    def panel_canvas_size(self, product_key: str) -> tuple[int, int]:
        spec = PRODUCT_CATALOG[product_key]["panel"]
        return self.cm(spec["bottom_cm"]), self.cm(spec["height_cm"])

    def _trap_width_at(self, product_key: str, y_px: int) -> int:
        """Horizontal trap width (px) at a distance ``y_px`` from the ferrule edge."""
        spec = PRODUCT_CATALOG[product_key]["panel"]
        pw, ph = self.panel_canvas_size(product_key)
        top = self.cm(float(spec.get("top_cm") or 0.0))
        bottom = self.cm(float(spec.get("bottom_cm") or pw))
        if spec.get("shape") == "triangle" or top <= 1:
            t = min(max(float(y_px) / max(ph, 1), 0.0), 1.0)
            return max(1, int(round(bottom * t)))
        t = min(max(float(y_px) / max(ph, 1), 0.0), 1.0)
        return max(1, int(round(top + (bottom - top) * t)))

    def artwork_box(self, product_key: str) -> tuple[int, int, int, int]:
        """Return (x, y, w, h) of Paula's designated printable zone on the flat panel.

        Width is clamped to the trap at the zone's top edge so the printable
        rectangle never overhangs the slanted panel sides (Travel/Trek apex).
        """
        spec = PRODUCT_CATALOG[product_key]["panel"]
        pw, ph = self.panel_canvas_size(product_key)
        art_w = self.cm(float(spec["artwork_width_cm"]))
        art_h = self.cm(float(spec["artwork_height_cm"]))
        offset = self.cm(
            float(
                spec.get("printable_bottom_margin_cm")
                or spec.get("logo_bottom_offset_cm")
                or 0.0
            )
        )
        bottom_y = ph - offset
        y = max(0, bottom_y - art_h)
        # Narrowest horizontal span of the zone is at its top (closer to ferrule).
        inset = max(2, self.cm(0.15))
        max_w = max(1, self._trap_width_at(product_key, y) - inset * 2)
        art_w = min(art_w, max_w)
        x = (pw - art_w) // 2
        return x, y, art_w, art_h

    def umbrella_logo_stamp_cm(
        self,
        product_key: str,
        logo: Image.Image,
        fit_mode: str = "auto",
    ) -> tuple[float, float, str]:
        """Resolve stamped logo width×height (cm) for an umbrella style."""
        from utils.catalog import resolve_umbrella_logo_fit, umbrella_panel_printable

        printable = umbrella_panel_printable(product_key)
        return resolve_umbrella_logo_fit(
            float(logo.width),
            float(logo.height),
            max_width_cm=printable["max_width_cm"],
            zone_height_cm=printable["zone_height_cm"],
            ideal_height_cm=printable["ideal_height_cm"],
            mode=fit_mode,
        )

    def fit_umbrella_logo(
        self,
        product_key: str,
        logo: Image.Image,
        fit_mode: str = "auto",
    ) -> tuple[Image.Image, tuple[float, float], str]:
        """Fit logo into Paula printable box; return (image, (w_cm, h_cm), mode)."""
        stamp_w, stamp_h, applied = self.umbrella_logo_stamp_cm(
            product_key, logo, fit_mode=fit_mode
        )
        fitted = self._fit_logo(logo, self.cm(stamp_w), self.cm(stamp_h))
        return fitted, (stamp_w, stamp_h), applied

    def render_panel_sample(
        self,
        product_key: str,
        fabric_rgb: tuple[int, int, int],
        logo: Image.Image | None,
        knockout: bool = True,
        annotated: bool = False,
        fit_mode: str = "auto",
    ) -> Image.Image:
        w, h = self.panel_canvas_size(product_key)
        poly = self.panel_polygon(product_key)
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.polygon(poly, fill=fabric_rgb + (255,))
        # subtle inner seam
        inset = [
            (p[0] + (w / 2 - p[0]) * 0.03, p[1] + (2 - p[1]) * 0.02 if p[1] < h / 2 else p[1] - 2)
            for p in poly
        ]
        draw.line(inset + [inset[0]], fill=shade_color(fabric_rgb, 1.25) + (180,), width=max(2, w // 180))

        # No filled printable plate — Paula max/ideal are stamped as callouts only.
        # A solid grey zone reads as artwork overlapping the trap (esp. white fills).
        if logo is not None:
            mark = self.prepare_logo(logo, knockout)
            ax, ay, aw, ah = self.artwork_box(product_key)
            fitted, _cm, _mode = self.fit_umbrella_logo(product_key, mark, fit_mode=fit_mode)
            lx = ax + (aw - fitted.width) // 2
            ly = ay + (ah - fitted.height) // 2
            img.paste(fitted, (lx, ly), fitted)

        if annotated:
            img = self._annotate_panel(img, product_key, poly)
        return img

    def render_logo_layer(
        self,
        product_key: str,
        logo: Image.Image | None,
        knockout: bool = True,
        fit_mode: str = "auto",
    ) -> Image.Image:
        """Transparent panel canvas with the mark centered in Paula's printable zone."""
        w, h = self.panel_canvas_size(product_key)
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        if logo is None:
            return layer
        mark = self.prepare_logo(logo, knockout)
        ax, ay, aw, ah = self.artwork_box(product_key)
        fitted, _cm, _mode = self.fit_umbrella_logo(product_key, mark, fit_mode=fit_mode)
        lx = ax + (aw - fitted.width) // 2
        ly = ay + (ah - fitted.height) // 2
        layer.paste(fitted, (lx, ly), fitted)
        return layer

    def _annotate_panel(self, panel: Image.Image, product_key: str, poly) -> Image.Image:
        spec = PRODUCT_CATALOG[product_key]["panel"]
        pad = self.cm(8)
        canvas = Image.new("RGBA", (panel.width + pad * 2, panel.height + pad), HEADER_BG + (255,))
        canvas.paste(panel, (pad, 0), panel)
        draw = ImageDraw.Draw(canvas)
        font = _font("sans", max(14, self.cm(0.7)))
        navy = NAVY + (255,)

        def label(xy, text):
            draw.text(xy, text, font=font, fill=navy)

        label((pad, panel.height + 4), f"{spec['bottom_cm']} cm")
        if spec["shape"] == "trapezoid":
            label((pad + (panel.width - self.cm(spec["top_cm"])) // 2, 4), f"{spec['top_cm']} cm")
        label((4, panel.height // 2), f"{spec['height_cm']} cm")
        return canvas

    # -------------------------------------------------------------- 3D canopy
    def _canopy_array(
        self,
        width: int,
        height: int,
        cx: float,
        cy: float,
        rx: float,
        ry: float,
        fabric: tuple[int, int, int],
        n_panels: int = 8,
    ) -> np.ndarray:
        yy, xx = np.ogrid[0:height, 0:width]
        nx = (xx - cx) / max(rx, 1)
        ny = (yy - cy) / max(ry, 1)
        r2 = nx * nx + ny * ny
        mask = r2 <= 1.0
        # Light canopies need a higher floor — the dark-fabric curve crushed White
        # (~242) to ~120 grey and made Proper wipe plates look like white marks.
        fabric_lum = (fabric[0] + fabric[1] + fabric[2]) / 3.0
        light_term = np.clip(-0.4 * nx - 0.55 * ny + 0.12, -1.0, 1.0)
        if fabric_lum >= 200.0:
            light = 0.94 + 0.06 * light_term
            shade_lo, shade_hi = 0.88, 1.02
        else:
            light = 0.52 + 0.48 * light_term
            shade_lo, shade_hi = 0.18, 1.15
        ang = (np.degrees(np.arctan2(ny, nx)) + 360.0) % 360.0
        # Front panel (index 0) is centered at 90° (down, toward the handle).
        rel = (ang - 90.0 + (180.0 / n_panels) + 360.0) % (360.0 / n_panels)
        half = 180.0 / n_panels
        seam = np.abs(rel - half)
        seam_dark = 0.70 + 0.30 * (seam / half)
        shade = np.clip(light * seam_dark, shade_lo, shade_hi)
        rgba = np.zeros((height, width, 4), dtype=np.uint8)
        for i, channel in enumerate(fabric):
            rgba[:, :, i] = np.where(mask, np.clip(channel * shade, 0, 255), 0).astype(np.uint8)
        rgba[:, :, 3] = np.where(mask, 255, 0).astype(np.uint8)
        return rgba

    @staticmethod
    def _upright_gore_quad(
        inner_a: tuple[float, float],
        inner_b: tuple[float, float],
        outer_a: tuple[float, float],
        outer_b: tuple[float, float],
    ) -> list[tuple[float, float]]:
        """Return TL, TR, BR, BL with the mark's head toward the ferrule and baseline at the hem.

        Source artwork is upright on the flat panel (narrow ferrule edge at the top, hem at
        the bottom). Mapping source-top → inner and source-bottom → outer keeps 'Proper'
        readable the same way as the official Front / Top worksheets.

        Left/right follows the gore's own tangent (cross product of inner→outer) so the
        quad never winds backwards — a reversed winding was flipping the word 180°.
        """
        inner_m = ((inner_a[0] + inner_b[0]) * 0.5, (inner_a[1] + inner_b[1]) * 0.5)
        outer_m = ((outer_a[0] + outer_b[0]) * 0.5, (outer_a[1] + outer_b[1]) * 0.5)
        radial_x = outer_m[0] - inner_m[0]
        radial_y = outer_m[1] - inner_m[1]
        # Screen-space left of the radial (y grows downward): (-radial_y, radial_x).
        side = -radial_y * (inner_a[0] - inner_m[0]) + radial_x * (inner_a[1] - inner_m[1])
        if side >= 0:
            inner_l, outer_l = inner_a, outer_a
            inner_r, outer_r = inner_b, outer_b
        else:
            inner_l, outer_l = inner_b, outer_b
            inner_r, outer_r = inner_a, outer_a
        return [inner_l, inner_r, outer_r, outer_l]

    def _front_panel_quad(
        self,
        cx: float,
        cy: float,
        rx: float,
        ry: float,
        n_panels: int,
        panel_index: int,
        inner: float = 0.42,
        outer: float = 0.98,
    ) -> list[tuple[float, float]]:
        span = 360.0 / n_panels
        # Panel 0 faces the camera (south / toward the handle), matching canopy shading.
        center_deg = 90.0 + panel_index * span
        a0 = math.radians(center_deg - span / 2)
        a1 = math.radians(center_deg + span / 2)

        def pt(t, ang):
            return (cx + rx * t * math.cos(ang), cy + ry * t * math.sin(ang))

        return self._upright_gore_quad(pt(inner, a0), pt(inner, a1), pt(outer, a0), pt(outer, a1))

    def render_front_view(
        self,
        product_key: str,
        fabric_rgb: tuple[int, int, int],
        logo: Image.Image | None,
        panel_indices: list[int],
        knockout: bool = True,
        size: tuple[int, int] = (1100, 900),
        fit_mode: str = "auto",
    ) -> Image.Image:
        w, h = size
        canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        spec = PRODUCT_CATALOG[product_key]
        # Product-aware canopy silhouette (Walk plate = wide curve; Travel compact;
        # Kids = shorter dome + hook handle per weatherman.com SKU photography).
        if product_key == "travel":
            cx, cy = w / 2, h * 0.34
            rx, ry = w * 0.34, h * 0.22  # flatter, compact travel canopy
            shaft_bot_frac = 0.72
        elif product_key == "kids":
            cx, cy = w / 2, h * 0.34
            rx, ry = w * 0.32, h * 0.28  # taller dome relative to width
            shaft_bot_frac = 0.74
        else:
            cx, cy = w / 2, h * 0.36
            rx, ry = w * 0.40, h * 0.30
            shaft_bot_frac = 0.78
        n = int(spec["canopy_panels"])

        canopy = Image.fromarray(self._canopy_array(w, h, cx, cy, rx, ry, fabric_rgb, n))
        canvas = Image.alpha_composite(canvas, canopy)

        # rim + ferrule (reflective piping on Travel / Kids / Walk-like fronts)
        draw = ImageDraw.Draw(canvas)
        reflective = bool(spec.get("reflective_trim")) or product_key in {"travel", "kids"}
        if reflective:
            piping = (214, 214, 210, 255)
            pipe_w = max(4, w // 160)
        else:
            piping = (236, 236, 232, 255) if sum(fabric_rgb) < 140 else shade_color(fabric_rgb, 0.45) + (255,)
            pipe_w = max(3, w // 220)
        draw.ellipse(
            (cx - rx, cy - ry, cx + rx, cy + ry),
            outline=piping,
            width=pipe_w,
        )
        ferrule_r = max(6, int(min(rx, ry) * 0.04))
        ferrule_fill = (48, 48, 50, 255) if product_key == "travel" else (210, 210, 210, 255)
        draw.ellipse(
            (cx - ferrule_r, cy - ferrule_r, cx + ferrule_r, cy + ferrule_r),
            fill=ferrule_fill,
            outline=(120, 120, 120, 255),
        )

        if logo is not None:
            layer = self.render_logo_layer(
                product_key, logo, knockout, fit_mode=fit_mode
            )
            for idx in panel_indices:
                quad = self._front_panel_quad(cx, cy, rx, ry, n, idx)
                warped = warp_to_quad(layer, (w, h), quad)
                canvas = Image.alpha_composite(canvas, warped)

        # shaft + handle
        shaft_x = int(cx)
        shaft_top = int(cy + ry * 0.15)
        shaft_bot = int(h * shaft_bot_frac)
        draw = ImageDraw.Draw(canvas)
        shaft_w = max(3, w // 160) if product_key in {"travel", "kids"} else max(4, w // 140)
        shaft_color = (40, 40, 44, 255) if product_key == "travel" else (90, 90, 90, 255)
        draw.line((shaft_x, shaft_top, shaft_x, shaft_bot), fill=shaft_color, width=shaft_w)
        handle_style = str(spec.get("handle_style") or "")
        if product_key == "kids" or handle_style == "hook":
            # J-hook kids handle (STEELBLUE-KIDS-UMBRELLA-FRONT): stem then left-open C.
            hook = (200, 200, 204, 255)
            thick = max(5, w // 90)
            stem_end = shaft_bot + int(h * 0.08)
            draw.line(
                (shaft_x, shaft_bot - 4, shaft_x, stem_end),
                fill=hook,
                width=thick,
            )
            # Arc opens left (classic crook), curve sits under the stem.
            hook_r = max(16, w // 30)
            arc_box = (
                shaft_x - hook_r,
                stem_end - int(h * 0.01),
                shaft_x + hook_r,
                stem_end + int(h * 0.12),
            )
            draw.arc(arc_box, start=270, end=90, fill=hook, width=thick)
        else:
            handle_color = (40, 32, 28, 255) if "golf" in product_key else (28, 28, 32, 255)
            hw = max(14, w // 32) if product_key == "travel" else max(18, w // 28)
            hh = max(22, h // 28) if product_key == "travel" else max(28, h // 22)
            draw.rounded_rectangle(
                (shaft_x - hw // 2, shaft_bot - 8, shaft_x + hw // 2, shaft_bot + hh),
                radius=hw // 3,
                fill=handle_color,
            )
            if product_key == "travel":
                # Wrist strap loop under the compact automatic grip.
                strap = (36, 36, 40, 255)
                sx0 = shaft_x - max(6, w // 80)
                sy0 = shaft_bot + hh - 2
                draw.ellipse(
                    (sx0, sy0, sx0 + max(14, w // 40), sy0 + max(18, h // 40)),
                    outline=strap,
                    width=max(2, w // 200),
                )
        return canvas

    def render_top_view(
        self,
        product_key: str,
        fabric_rgb: tuple[int, int, int],
        logo: Image.Image | None,
        panel_indices: list[int],
        knockout: bool = True,
        size: tuple[int, int] = (1000, 1000),
    ) -> Image.Image:
        """Schematic top view matching the official worksheet: logo at 3 o'clock."""
        w, h = size
        canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        cx, cy = w / 2, h / 2
        r = min(w, h) * 0.32
        n = int(PRODUCT_CATALOG[product_key]["canopy_panels"])
        layout = PRODUCT_CATALOG[product_key].get("worksheet_layout") or "stick"
        double_canopy = bool(PRODUCT_CATALOG[product_key].get("double_canopy"))
        logo_idx = panel_indices[0] if panel_indices else 0

        def vertex(i: int, radius: float = r) -> tuple[float, float]:
            # Panel 0 is east (3 o'clock), as on the official Walk / Golf top diagrams.
            span = 360.0 / n
            ang = math.radians(-span / 2 + i * span)
            return (cx + radius * math.cos(ang), cy + radius * math.sin(ang))

        verts = [vertex(i) for i in range(n)]
        line = (168, 168, 172, 255)
        fill_idle = (232, 232, 228, 255)
        fill_logo = fabric_rgb + (255,)

        for i in range(n):
            poly = [(cx, cy), verts[i], verts[(i + 1) % n]]
            draw.polygon(poly, fill=fill_logo if i == logo_idx else fill_idle, outline=line)

        # Trek double-canopy vent ring (Highland / production top-view callout).
        if double_canopy:
            inner_r = r * 0.70
            inner = [vertex(i, inner_r) for i in range(n)]
            draw.polygon(inner, outline=line)
            for i in range(n):
                draw.line((*verts[i], *inner[i]), fill=line, width=1)

        if logo is not None:
            # Official top diagrams keep the company mark upright and horizontal
            # on the 3 o'clock gore (a landscape block, not a radially spun word).
            mark = self.prepare_logo(logo, knockout)
            for idx in panel_indices:
                a0 = verts[idx]
                a1 = verts[(idx + 1) % n]
                mx = (a0[0] + a1[0]) / 2
                my = (a0[1] + a1[1]) / 2
                px = cx + (mx - cx) * 0.62
                py = cy + (my - cy) * 0.62
                chord = math.hypot(a1[0] - a0[0], a1[1] - a0[1])
                fitted = self._fit_logo(mark, max(24, int(chord * 0.72)), max(16, int(r * 0.10)))
                canvas.paste(
                    fitted,
                    (int(px - fitted.width / 2), int(py - fitted.height / 2)),
                    fitted,
                )
            draw = ImageDraw.Draw(canvas)

        for v in verts:
            draw.line((cx, cy, v[0], v[1]), fill=line, width=2)
        draw.polygon(verts, outline=line)
        draw.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), fill=(220, 220, 220, 255), outline=line)

        def panel_point(index: int, t: float) -> tuple[float, float]:
            a0, a1 = verts[index], verts[(index + 1) % n]
            mx = (a0[0] + a1[0]) / 2
            my = (a0[1] + a1[1]) / 2
            return (cx + (mx - cx) * t, cy + (my - cy) * t)

        # Closing straps: two adjacent north / north-west panels (official ~10–12 o'clock).
        strap_color = shade_color(fabric_rgb, 0.82) + (255,)
        strap_pts = []
        for i in (5, 6):
            sx, sy = panel_point(i % n, 0.72)
            box = (sx - 14, sy - 6, sx + 14, sy + 6)
            draw.rounded_rectangle(box, radius=3, fill=strap_color, outline=line)
            strap_pts.append((sx, sy))

        # WM canopy logo at 6 o'clock (south), matching the official callout.
        wm_i = 2 % n
        wx, wy = panel_point(wm_i, 0.78)
        mark_size = max(28, int(min(w, h) * 0.055))
        mark = self.weatherman_mark(mark_size, fill=WHITE, bg=fabric_rgb)
        canvas.paste(mark, (int(wx - mark_size / 2), int(wy - mark_size / 2)), mark)

        font = _font("sans", max(18, int(min(w, h) * 0.028)))
        navy = NAVY + (255,)

        def leader(anchor: tuple[float, float], text_xy: tuple[float, float], text: str, align: str = "left"):
            ax, ay = anchor
            tx, ty = text_xy
            draw.line((ax, ay, tx, ty), fill=navy, width=2)
            draw.ellipse((ax - 4, ay - 4, ax + 4, ay + 4), fill=navy)
            bbox = draw.textbbox((0, 0), text, font=font)
            tw = bbox[2] - bbox[0]
            draw.text((tx if align == "left" else tx - tw, ty - 8), text, font=font, fill=navy)

        lx, ly = panel_point(logo_idx, 0.62)
        if layout == "golf":
            leader((lx, ly), (cx + r + 36, cy - 8), "Logo")
            leader(strap_pts[1], (cx - 40, cy - r - 36), "SELF FABRIC Closing Strap", align="right")
            leader((wx, wy), (cx - 20, cy + r + 40), "WM Logo", align="right")
        elif double_canopy:
            # Highland Trek top view: Closing Strap + Bottom Canopy on vented canopy.
            leader((lx, ly), (cx + r + 28, cy - 10), "Company Logo")
            leader(strap_pts[1], (cx - 24, cy - r - 52), "Closing Strap", align="right")
            leader(strap_pts[0], (cx - 24, cy - r - 24), "Bottom Canopy", align="right")
            leader((wx, wy), (cx + 12, cy + r + 36), "New WM Canopy Logo")
        else:
            leader((lx, ly), (cx + r + 28, cy - 10), "Company Logo")
            leader(strap_pts[1], (cx - 24, cy - r - 40), "Closing Straps", align="right")
            leader((wx, wy), (cx + 12, cy + r + 36), "New WM Canopy Logo")
        return canvas

    def render_sleeve(
        self,
        product_key: str,
        fabric_rgb: tuple[int, int, int],
        logo: Image.Image | None,
        knockout: bool = True,
        view: str = "right",
        size: tuple[int, int] = (320, 980),
    ) -> Image.Image:
        """view: left | right | flat | closed | closed_horizontal."""
        if view == "closed_horizontal":
            return self.render_closed_horizontal(
                product_key, fabric_rgb, logo, knockout=knockout, size=size
            )
        spec = PRODUCT_CATALOG[product_key]["sleeve"]
        w, h = size
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        if view == "flat":
            body = (int(w * 0.12), int(h * 0.04), int(w * 0.88), int(h * 0.96))
            draw.rectangle(body, fill=fabric_rgb + (255,))
        else:
            # Travel sleeves are compact/squared; Walk peers stay long-tapered.
            if product_key == "travel":
                top_w = w * 0.40
                bot_w = w * 0.34
                body_bot = 0.78
            elif product_key == "kids":
                top_w = w * 0.34
                bot_w = w * 0.26
                body_bot = 0.86
            else:
                top_w = w * (0.42 if view == "closed" else 0.38)
                bot_w = w * 0.22
                body_bot = 0.92
            cy_pad = h * 0.04
            poly = [
                (w / 2 - top_w, cy_pad),
                (w / 2 + top_w, cy_pad),
                (w / 2 + bot_w, h * body_bot),
                (w / 2 - bot_w, h * body_bot),
            ]
            draw.polygon(poly, fill=fabric_rgb + (255,))
            draw.ellipse(
                (w / 2 - top_w, cy_pad - 12, w / 2 + top_w, cy_pad + 18),
                fill=shade_color(fabric_rgb, 1.15) + (255,),
            )
            # Travel / Trek production sleeves carry 360° reflective trim at the mouth.
            if PRODUCT_CATALOG[product_key].get("reflective_trim"):
                trim = (214, 214, 210, 255)
                band = max(3, int(h * 0.012))
                draw.rectangle(
                    (
                        int(w / 2 - top_w),
                        int(cy_pad),
                        int(w / 2 + top_w),
                        int(cy_pad + band),
                    ),
                    fill=trim,
                )
            handle_style = str(PRODUCT_CATALOG[product_key].get("handle_style") or "")
            if product_key == "kids" or handle_style == "hook":
                hook = (200, 200, 204, 255)
                hx = w / 2
                hy = h * body_bot
                draw.line((hx, hy, hx, hy + h * 0.06), fill=hook, width=max(5, w // 18))
                arc = (hx - w * 0.18, hy + h * 0.02, hx + w * 0.22, hy + h * 0.14)
                draw.arc(arc, start=0, end=180, fill=hook, width=max(5, w // 18))
            else:
                handle_w = w * (0.14 if product_key == "travel" else 0.10)
                draw.rounded_rectangle(
                    (w / 2 - handle_w, h * body_bot - 4, w / 2 + handle_w, h * 0.98),
                    radius=8,
                    fill=(36, 30, 26, 255),
                )

        # WM mark near the hem
        mark_size = max(28, int(w * 0.22))
        mark = self.weatherman_mark(mark_size, fill=WHITE, bg=fabric_rgb)
        hem_y = int(h * 0.70) if product_key == "travel" else (
            int(h * 0.82) if view != "flat" else int(h * 0.88)
        )
        img.paste(mark, ((w - mark_size) // 2, hem_y), mark)

        place_client = spec.get("client_logo_on_sleeve", product_key == "golf_essential")
        if view == "left":
            place_client = False
        if logo is not None and place_client:
            prepared = self.prepare_logo(logo, knockout)
            logo_h = self.cm(spec["logo_height_cm"])
            offset = self.cm(spec["logo_bottom_offset_cm"])
            # Scale centimetre sleeve mapping into this pixel height (~70 cm tall sleeve).
            sleeve_cm = 70.0
            px_per = h / sleeve_cm
            target_h = max(20, int(spec["logo_height_cm"] * px_per))
            target_off = int(spec["logo_bottom_offset_cm"] * px_per)
            _ = (logo_h, offset)
            fitted = self._fit_logo(prepared, int(w * 0.55), target_h)
            rotated = fitted.rotate(90, expand=True, resample=Image.Resampling.BICUBIC)
            lx = (w - rotated.width) // 2
            ly = h - target_off - rotated.height - int(h * 0.10)
            img.paste(rotated, (lx, ly), rotated)
        return img.filter(ImageFilter.SMOOTH)

    def render_closed_horizontal(
        self,
        product_key: str,
        fabric_rgb: tuple[int, int, int],
        logo: Image.Image | None = None,
        knockout: bool = True,
        size: tuple[int, int] = (1100, 380),
    ) -> Image.Image:
        """Horizontal closed / sleeved lifestyle matching the Walk plate orientation.

        Travel: compact squared sleeve + reflective mouth + automatic grip.
        Kids: folded stick wrap with hook handle (STEELBLUE-KIDS-UMBRELLA-FRONT).
        """
        w, h = size
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        cy = h * 0.48
        body_h = h * (0.42 if product_key == "travel" else 0.36)
        if product_key == "kids":
            # Folded canopy wrap — tip left, hook handle right.
            x0, x1 = w * 0.08, w * 0.72
            y0, y1 = cy - body_h / 2, cy + body_h / 2
            draw.rounded_rectangle((x0, y0, x1, y1), radius=int(body_h * 0.35), fill=fabric_rgb + (255,))
            # Underside bunch near handle
            draw.ellipse(
                (x1 - body_h * 0.9, y0 - 2, x1 + body_h * 0.15, y1 + 2),
                fill=shade_color(fabric_rgb, 1.18) + (255,),
            )
            # Closure strap
            strap_y0 = cy - body_h * 0.22
            strap_y1 = cy + body_h * 0.22
            draw.rounded_rectangle(
                (x1 - body_h * 1.1, strap_y0, x1 - body_h * 0.15, strap_y1),
                radius=4,
                fill=shade_color(fabric_rgb, 0.88) + (255,),
            )
            tip_r = max(4, int(body_h * 0.18))
            draw.ellipse(
                (x0 - tip_r, cy - tip_r, x0 + tip_r, cy + tip_r),
                fill=(200, 200, 204, 255),
            )
            # Hook handle
            hook = (200, 200, 204, 255)
            hx = x1 + w * 0.02
            draw.line((hx, cy, hx + w * 0.08, cy), fill=hook, width=max(5, int(body_h * 0.28)))
            arc = (hx + w * 0.02, cy - body_h * 0.85, hx + w * 0.18, cy + body_h * 0.85)
            draw.arc(arc, start=270, end=90, fill=hook, width=max(5, int(body_h * 0.28)))
        else:
            # Compact travel sleeve — tip left, handle right, reflective mouth.
            x0, x1 = w * 0.10, w * 0.78
            y0, y1 = cy - body_h / 2, cy + body_h / 2
            radius = max(6, int(body_h * 0.18))
            draw.rounded_rectangle(
                (x0, y0, x1, y1),
                radius=radius,
                fill=fabric_rgb + (255,),
            )
            # Light sleeves need a hairline edge or they read as floating white marks.
            if sum(fabric_rgb) / 3.0 >= 200.0:
                edge = shade_color(fabric_rgb, 0.72) + (255,)
                draw.rounded_rectangle(
                    (x0, y0, x1, y1),
                    radius=radius,
                    outline=edge,
                    width=max(2, int(h * 0.02)),
                )
            if PRODUCT_CATALOG[product_key].get("reflective_trim"):
                trim = (214, 214, 210, 255)
                band = max(3, int(w * 0.008))
                draw.rectangle((x1 - band, y0, x1, y1), fill=trim)
            # Automatic grip + strap
            hx0 = x1 + 2
            hw = w * 0.10
            hh = body_h * 0.72
            draw.rounded_rectangle(
                (hx0, cy - hh / 2, hx0 + hw, cy + hh / 2),
                radius=max(4, int(hh * 0.25)),
                fill=(28, 28, 32, 255),
            )
            draw.ellipse(
                (hx0 + hw * 0.55, cy - hh * 0.55, hx0 + hw * 1.15, cy + hh * 0.55),
                outline=(36, 36, 40, 255),
                width=max(2, int(h * 0.025)),
            )
            # Tip
            tip_r = max(4, int(body_h * 0.16))
            draw.ellipse(
                (x0 - tip_r, cy - tip_r, x0 + tip_r, cy + tip_r),
                fill=shade_color(fabric_rgb, 0.75) + (255,),
            )
            # Sleeve wordmark zone — client logo when present, else leave clean fabric.
            if logo is not None:
                prepared = self.prepare_logo(logo, knockout)
                fitted = self._fit_logo(prepared, int((x1 - x0) * 0.28), int(body_h * 0.55))
                img.paste(
                    fitted,
                    (int(x0 + (x1 - x0) * 0.55 - fitted.width / 2), int(cy - fitted.height / 2)),
                    fitted,
                )
        return img.filter(ImageFilter.SMOOTH)

    def render_all_views(
        self,
        job: JobSpec,
        logo: Image.Image | None,
        export: bool = False,
    ) -> dict[str, Image.Image]:
        views: dict[str, Image.Image] = {}
        for key in job.product_keys:
            if key not in PRODUCT_CATALOG:
                continue
            n = int(PRODUCT_CATALOG[key]["canopy_panels"])
            panels = job.logo_panels(n)
            prefix = key
            front_size = (1400, 1100) if export else (900, 720)
            top_size = (1100, 1100) if export else (720, 720)
            sleeve_size = (360, 1100) if export else (240, 720)
            mode = job.resolved_knockout()
            fit_mode = str(getattr(job, "logo_fit_mode", None) or "auto")
            views[f"{prefix}_front"] = self.render_front_view(
                key,
                job.fabric_rgb,
                logo,
                panels,
                mode,
                front_size,
                fit_mode=fit_mode,
            )
            views[f"{prefix}_top"] = self.render_top_view(
                key, job.fabric_rgb, logo, panels, mode, top_size
            )
            views[f"{prefix}_panel"] = self.render_panel_sample(
                key,
                job.fabric_rgb,
                logo,
                mode,
                annotated=False,
                fit_mode=fit_mode,
            )
            views[f"{prefix}_sleeve_left"] = self.render_sleeve(
                key, job.fabric_rgb, logo, mode, "left", sleeve_size
            )
            views[f"{prefix}_sleeve_right"] = self.render_sleeve(
                key, job.fabric_rgb, logo, mode, "right", sleeve_size
            )
            views[f"{prefix}_sleeve_flat"] = self.render_sleeve(
                key, job.fabric_rgb, logo, mode, "flat", (420, 1100) if export else (280, 720)
            )
            views[f"{prefix}_sleeve_closed"] = self.render_sleeve(
                key, job.fabric_rgb, logo, mode, "closed", (300, 700) if export else (200, 480)
            )
        return views

    def ensure_templates(self) -> list[Path]:
        """Write base (logo-less) templates so assets/templates/ is populated."""
        TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        fabric = FABRIC_COLORS["Black (NRF 001)"]
        for key in PRODUCT_CATALOG:
            mapping = {
                f"{key}_front.png": self.render_front_view(key, fabric, None, [0], size=(900, 720)),
                f"{key}_top.png": self.render_top_view(key, fabric, None, [0], size=(720, 720)),
                f"{key}_panel.png": self.render_panel_sample(key, fabric, None),
                f"{key}_sleeve.png": self.render_sleeve(key, fabric, None, view="right", size=(240, 720)),
            }
            for name, image in mapping.items():
                path = TEMPLATE_DIR / name
                image.convert("RGBA").save(path)
                written.append(path)
        mark = self.weatherman_mark(256)
        mark_path = TEMPLATE_DIR / "wm_mark.png"
        mark.save(mark_path)
        written.append(mark_path)
        return written


def fit_logo_uniform(
    logo: Image.Image,
    max_w: int,
    max_h: int,
    *,
    crisp: bool = False,
    crisp_threshold: int = 96,
) -> Image.Image:
    """Scale logo with ``min(max_w/w, max_h/h)`` so kerning and aspect stay intact.

    When ``crisp`` is True, alpha is hardened after resize so LANCZOS fringe
    does not feather the mark into the plate (Artwork callout). Hat photo stamps
    pass a high ``crisp_threshold`` and use NEAREST scale so soft AA cannot
    inflate into opaque white spray on navy fabric.
    """
    img = logo.convert("RGBA")
    if img.width < 1 or img.height < 1:
        return img
    scale = min(max(1, int(max_w)) / img.width, max(1, int(max_h)) / img.height)
    hard = bool(crisp) and int(crisp_threshold) >= 140
    if scale >= 0.999 and img.width <= max_w and img.height <= max_h:
        out = img
    else:
        nw = max(1, int(round(img.width * scale)))
        nh = max(1, int(round(nw * img.height / img.width)))
        if nh > max_h:
            nh = max(1, int(max_h))
            nw = max(1, int(round(nh * img.width / img.height)))
        # NEAREST preserves binary alpha; LANCZOS reintroduces soft fringe.
        resample = Image.Resampling.NEAREST if hard else Image.Resampling.LANCZOS
        out = img.resize((nw, nh), resample)
    if crisp:
        arr = np.array(out)
        alpha = arr[:, :, 3]
        cut = max(1, min(250, int(crisp_threshold)))
        # Drop soft fringe; keep near-opaque ink fully solid (no mid-alpha spray).
        solid = alpha >= cut
        arr[:, :, 3] = np.where(solid, 255, 0).astype(np.uint8)
        out = Image.fromarray(arr, "RGBA")
    return out


def _load_alpha_mask(
    path: Path,
    size: tuple[int, int],
    *,
    feather: bool = False,
) -> Image.Image | None:
    """Load a static 8-bit ``L`` mask, resized to ``size``, or None if unavailable."""
    try:
        if not path.is_file():
            return None
        with Image.open(path) as mask:
            alpha = mask.convert("L")
        if alpha.size != size:
            if size[0] < 1 or size[1] < 1:
                return None
            alpha = alpha.resize(size, Image.Resampling.BILINEAR)
        if feather:
            alpha = alpha.filter(ImageFilter.GaussianBlur(radius=1))
        return alpha
    except Exception:
        return None


def _mask_bbox(alpha_u8: np.ndarray, threshold: int = 5) -> tuple[int, int, int, int] | None:
    """Return inclusive-exclusive (y0, y1, x0, x1) for pixels above threshold."""
    ys, xs = np.where(alpha_u8 > threshold)
    if ys.size == 0:
        return None
    return int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1


def _match_layer(image: Image.Image, size: tuple[int, int], mode: str) -> Image.Image:
    """Force ``image`` to ``size`` and ``mode`` so Image.composite cannot fail."""
    out = image.convert(mode)
    if out.size != size:
        if size[0] < 1 or size[1] < 1:
            return Image.new(mode, (max(1, size[0]), max(1, size[1])))
        out = out.resize(size, Image.Resampling.BILINEAR)
    return out


def _punch_mask_rect(mask: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    """Zero a rectangular region in an L-mode mask (no tint / no spill)."""
    out = mask.convert("L")
    x, y, w, h = box
    if w < 1 or h < 1:
        return out
    x0 = max(0, int(x))
    y0 = max(0, int(y))
    x1 = min(out.width, x0 + int(w))
    y1 = min(out.height, y0 + int(h))
    if x1 <= x0 or y1 <= y0:
        return out
    arr = np.array(out)
    arr[y0:y1, x0:x1] = 0
    return Image.fromarray(arr, "L")


def _normalize_fabric_key(name: str | None) -> str:
    """Lowercase token used to match catalog names like ``Sage`` / ``Steel Blue``."""
    return " ".join(str(name or "").lower().replace("—", " ").replace("-", " ").split())


def _backpack_fabric_slot_key(fabric_name: str | None) -> str:
    color_key = _normalize_fabric_key(fabric_name)
    if "steel" in color_key:
        return "steel"
    if "sage" in color_key:
        return "sage"
    return "black"


def _pdf_cm_box(
    center_x: float,
    center_y: float,
    width_cm: float,
    height_cm: float,
) -> tuple[float, float, float, float]:
    """PDF-point box centered on a worksheet anchor (72 pt/in)."""
    w = float(width_cm) / 2.54 * 72.0
    h = float(height_cm) / 2.54 * 72.0
    return (float(center_x) - w / 2.0, float(center_y) - h / 2.0, w, h)


def backpack_pdf_gs_draw_box(placement: str | None = None) -> tuple[float, float, float, float]:
    """Graphic Sample artwork bounding box — source of truth for logo placement."""
    art_w, art_h = backpack_artwork_cm(placement)
    cx, cy = backpack_pdf_draw_center(placement)
    return _pdf_cm_box(cx, cy, art_w, art_h)


def map_backpack_gs_box_to_front(
    gs_box: tuple[float, float, float, float],
    fabric_name: str | None = None,
    *,
    x_nudge: float | None = None,
    y_nudge: float | None = None,
    stamp_scale: float | None = None,
) -> tuple[float, float, float, float]:
    """Map a Graphic Sample artwork box onto the Front View lifestyle photo.

    Upper-center Proper badge per fabric calibrates origin + size scale. Placement
    offsets keep the same relative GS deltas, compressed by
    ``_BACKPACK_GS_TO_FRONT_POS_SCALE`` for photo foreshortening.
    ``x_nudge`` / ``y_nudge`` / ``stamp_scale`` override the fabric anchor per placement.
    """
    anchor = get_backpack_pdf_front_anchor(fabric_name)
    ref_box = tuple(float(v) for v in (anchor.get("box") or (0.0, 0.0, 1.0, 1.0)))
    gs_ref = backpack_pdf_gs_draw_box("upper_center")
    gx, gy, gw, gh = (float(v) for v in gs_box)
    rx, ry, rw, rh = gs_ref
    ax, ay, aw, ah = ref_box
    if rw < 1e-6 or rh < 1e-6:
        return ref_box
    gcx, gcy = gx + gw / 2.0, gy + gh / 2.0
    rcx, rcy = rx + rw / 2.0, ry + rh / 2.0
    acx, acy = ax + aw / 2.0, ay + ah / 2.0
    sx, sy = _BACKPACK_GS_TO_FRONT_POS_SCALE
    size_sx = aw / rw
    size_sy = ah / rh
    # Center-anchor the mapped box, then apply placement/fabric overrides.
    nudge_x = float(anchor.get("x_nudge") or 0.0) if x_nudge is None else float(x_nudge)
    nudge_y = float(anchor.get("y_nudge") or 0.0) if y_nudge is None else float(y_nudge)
    scale = (
        float(anchor.get("stamp_scale") or 1.0)
        if stamp_scale is None
        else float(stamp_scale)
    )
    scale = max(0.45, min(1.25, scale))
    fcx = acx + (gcx - rcx) * sx + nudge_x
    fcy = acy + (gcy - rcy) * sy + nudge_y
    fw = gw * size_sx * scale
    fh = gh * size_sy * scale
    return (fcx - fw / 2.0, fcy - fh / 2.0, fw, fh)


def _scale_box_about_center(
    box: tuple[float, float, float, float],
    scale: float,
) -> tuple[float, float, float, float]:
    """Shrink/grow a PDF box about its center (keeps placement midline)."""
    x, y, w, h = (float(v) for v in box)
    s = max(0.45, min(1.25, float(scale)))
    nw, nh = w * s, h * s
    cx, cy = x + w / 2.0, y + h / 2.0
    return (cx - nw / 2.0, cy - nh / 2.0, nw, nh)


def _shift_box_x(
    box: tuple[float, float, float, float],
    dx: float,
) -> tuple[float, float, float, float]:
    x, y, w, h = (float(v) for v in box)
    return (x + float(dx), y, w, h)


def _shift_box(
    box: tuple[float, float, float, float],
    dx: float = 0.0,
    dy: float = 0.0,
) -> tuple[float, float, float, float]:
    x, y, w, h = (float(v) for v in box)
    return (x + float(dx), y + float(dy), w, h)


def _union_box(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    ax, ay, aw, ah = (float(v) for v in a)
    bx, by, bw, bh = (float(v) for v in b)
    x0, y0 = min(ax, bx), min(ay, by)
    x1, y1 = max(ax + aw, bx + bw), max(ay + ah, by + bh)
    return (x0, y0, x1 - x0, y1 - y0)


def _front_cover_from_box(
    box: tuple[float, float, float, float],
    anchor: dict[str, Any],
) -> tuple[float, float, float, float]:
    """Heal zone around a mapped Front box, matching the upper-center cover pad."""
    bx, by, bw, bh = (float(v) for v in box)
    ref_box = anchor.get("box")
    ref_cover = anchor.get("cover")
    if ref_box and ref_cover:
        rx, ry, rw, rh = (float(v) for v in ref_box)
        cx, cy, cw, ch = (float(v) for v in ref_cover)
        pad_l, pad_t = rx - cx, ry - cy
        pad_r, pad_b = (cx + cw) - (rx + rw), (cy + ch) - (ry + rh)
    else:
        pad_l = pad_t = pad_r = 20.0
        pad_b = 15.0
    return (
        bx - pad_l,
        by - pad_t,
        bw + pad_l + pad_r,
        bh + pad_t + pad_b,
    )


def get_backpack_pdf_front_anchor(fabric_name: str | None = None) -> dict[str, Any]:
    """Upper-center Proper badge that calibrates GS→Front mapping for a fabric."""
    by_color = BACKPACK_PDF_FRONT_OVERLAYS["upper_center"]
    slot = by_color.get(_backpack_fabric_slot_key(fabric_name)) or by_color["black"]
    return dict(slot)


def get_backpack_pdf_front_slot(
    fabric_name: str | None = None,
    placement: str | None = None,
) -> dict[str, Any]:
    """Front photo logo slot for the active placement.

    Upper / Center: box from Graphic Sample via ``map_backpack_gs_box_to_front``.
    Lower-right: measured Proper pocket box (avoids GS pos-scale landing above
    the baked mark and leaving a duplicate).
    """
    from utils.catalog import resolve_backpack_placement

    place = resolve_backpack_placement(placement)
    place_key = str(place.get("key") or "upper_center")
    fabric_key = _backpack_fabric_slot_key(fabric_name)
    anchor = get_backpack_pdf_front_anchor(fabric_name)
    slot = {
        "erase": "photo",
        "rotate_after_fit": True,
        "fit_pad": float(anchor.get("fit_pad") if anchor.get("fit_pad") is not None else 0.08),
        "rotate": float(anchor.get("rotate") or 0.0),
    }
    place_overlay = BACKPACK_PDF_FRONT_OVERLAYS.get(place_key) or {}
    place_slot = place_overlay.get(fabric_key) or place_overlay.get("black") or {}
    if place_slot.get("rotate") is not None:
        slot["rotate"] = float(place_slot["rotate"])
    if place_slot.get("rotate_after_fit") is not None:
        slot["rotate_after_fit"] = bool(place_slot["rotate_after_fit"])
    if place_slot.get("fit_pad") is not None:
        slot["fit_pad"] = float(place_slot["fit_pad"])

    gs_box = backpack_pdf_gs_draw_box(place_key)
    slot["gs_box"] = gs_box
    place_nudge = (
        float(place_slot["x_nudge"])
        if place_slot.get("x_nudge") is not None
        else None
    )
    place_y_nudge = (
        float(place_slot["y_nudge"])
        if place_slot.get("y_nudge") is not None
        else None
    )
    place_scale = (
        float(place_slot["stamp_scale"])
        if place_slot.get("stamp_scale") is not None
        else None
    )
    # Explicit photo box (upper_center anchor / lower-right pocket) wins over
    # pure GS→Front mapping — apply x_nudge AND y_nudge on this path.
    if place_slot.get("box"):
        dx = float(place_nudge or 0.0)
        dy = float(place_y_nudge or 0.0)
        base_box = tuple(float(v) for v in place_slot["box"])
        front_box = _shift_box(base_box, dx, dy)
        if place_scale is not None:
            front_box = _scale_box_about_center(front_box, place_scale)
        slot["box"] = front_box
        if place_slot.get("cover"):
            base_cover = tuple(float(v) for v in place_slot["cover"])
            shifted_cover = _shift_box(base_cover, dx, dy)
            # Stamp-local cover stays tight (AABB union of base+shift spills past
            # the bag edge as a fabric-colored plate on Steel Blue). Heal both
            # zones separately via heal_covers so baked Proper is still wiped.
            slot["cover"] = shifted_cover
            if abs(dx) > 0.1 or abs(dy) > 0.1:
                slot["heal_covers"] = [base_cover, shifted_cover]
            else:
                slot["heal_covers"] = [base_cover]
        else:
            slot["cover"] = _front_cover_from_box(front_box, anchor)
            slot["heal_covers"] = [slot["cover"]]
        return slot

    # Center must not inherit upper_center y_nudge from the fabric anchor.
    if place_key == "center":
        map_y_nudge = 0.0
    elif place_y_nudge is not None:
        map_y_nudge = place_y_nudge
    elif place_key == "upper_center":
        map_y_nudge = float(anchor.get("y_nudge") or 0.0)
    else:
        map_y_nudge = 0.0
    front_box = map_backpack_gs_box_to_front(
        gs_box,
        fabric_name,
        x_nudge=place_nudge,
        y_nudge=map_y_nudge,
        stamp_scale=place_scale,
    )
    slot["box"] = front_box
    slot["cover"] = _front_cover_from_box(front_box, anchor)
    return slot


def backpack_pdf_front_heal_slots(
    fabric_name: str | None = None,
    placement: str | None = None,
) -> list[dict[str, Any]]:
    """Front photo heal slots for the active Paula page.

    Only clear placements that can leave baked Proper on this page — healing
    every zone on Upper-center pages painted fabric plates past the bag edge.
    """
    from utils.catalog import resolve_backpack_placement

    place = resolve_backpack_placement(placement)
    place_key = str(place.get("key") or "upper_center")
    if place_key == "upper_center":
        keys = ("upper_center",)
    elif place_key == "center":
        keys = ("upper_center", "center")
    else:
        keys = ("upper_center", "center", "lower_right_center")
    return [get_backpack_pdf_front_slot(fabric_name, key) for key in keys]


def backpack_pdf_front_heal_boxes(slot: dict[str, Any]) -> list[tuple[float, float, float, float]]:
    """Tight heal rectangles for a Front slot (avoids oversized AABB unions)."""
    covers = slot.get("heal_covers")
    if covers:
        out: list[tuple[float, float, float, float]] = []
        for c in covers:
            if c:
                out.append(tuple(float(v) for v in c))
        if out:
            return out
    single = slot.get("cover") or slot.get("box")
    if single:
        return [tuple(float(v) for v in single)]
    return []


def backpack_logo_fill_rgb(logo_color_name: str | None) -> tuple[int, int, int] | None:
    """Return in-place Front View / vector fill for Logo / graphic color.

    - Pantone Black C → ``#000000``
    - Pantone White C → ``#FFFFFF``
    - Match uploaded art → ``None`` (keep native SVG / Paula baked ink)
    - Other named inks → catalog RGB
    """
    from utils.catalog import is_full_color_logo, logo_color_rgb

    token = " ".join(str(logo_color_name or "").lower().replace("-", " ").split())
    if not token or is_full_color_logo(logo_color_name):
        return None
    if "black" in token:
        return LOGO_FILL_BLACK
    if "white" in token:
        return LOGO_FILL_WHITE
    return logo_color_rgb(logo_color_name)


def recolor_bright_ink_inplace(
    image: Image.Image,
    fill_rgb: tuple[int, int, int],
    *,
    bright_threshold: float = 200.0,
) -> Image.Image:
    """Build a transparent overlay that recolors near-white logo ink only.

    Returns RGBA where glyph pixels are filled with ``fill_rgb`` and fabric /
    background pixels stay fully transparent — never paints a solid rectangle
    over the bag photo. White ink is detected at high luminance, then the mask
    is dilated a couple of pixels so anti-aliased fringes are covered without
    pulling mid-tone fabrics (Sage ≈ lum 145) into the fill.
    """
    rgba = image.convert("RGBA")
    arr = np.array(rgba)
    rgb = arr[:, :, :3].astype(np.float32)
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    thr = float(bright_threshold)
    hard = (lum >= thr).astype(np.uint8) * 255
    if not hard.any():
        return Image.new("RGBA", rgba.size, (0, 0, 0, 0))
    # Expand 1–2 px so soft AA edges hitch a ride; fabric stays outside.
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    dilated = cv2.dilate(hard, kernel, iterations=2)
    alpha = np.zeros(lum.shape, dtype=np.float32)
    alpha[hard > 0] = 255.0
    # Dilated rim: only cover pixels that are still bright ink / AA — never
    # mid-tone fabric (Sage ~145), which would read as a dark rectangle.
    rim = (dilated > 0) & (hard == 0) & (lum >= 185.0)
    alpha[rim] = 255.0
    out = np.zeros_like(arr)
    out[:, :, 0] = int(fill_rgb[0])
    out[:, :, 1] = int(fill_rgb[1])
    out[:, :, 2] = int(fill_rgb[2])
    out[:, :, 3] = np.clip(alpha, 0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def backpack_pdf_baked_gs_cover(placement: str | None = None) -> tuple[float, float, float, float]:
    """Paula baked Graphic Sample mark cover for the active placement page."""
    from utils.catalog import resolve_backpack_placement

    place = resolve_backpack_placement(placement)
    key = str(place.get("key") or "upper_center")
    return BACKPACK_PDF_BAKED_GS_COVERS.get(key, BACKPACK_PDF_BAKED_GS_COVERS["upper_center"])


def backpack_pdf_draw_center(placement: str | None = None) -> tuple[float, float]:
    """Graphic Sample stamp center on the Paula v2 PDF vector overlay path."""
    from utils.catalog import resolve_backpack_placement

    place = resolve_backpack_placement(placement)
    key = str(place.get("key") or "upper_center")
    return BACKPACK_PDF_DRAW_CENTERS.get(key, BACKPACK_PDF_DRAW_CENTERS["upper_center"])


def get_backpack_front_slot(
    fabric_name: str | None,
    placement: str | None = None,
) -> dict[str, Any]:
    """Return the calibrated Front View photo logo slot for placement × colorway.

    Placement modes (Style #: 40002):
      upper_center — Options #1–#3 · 13.3 × 3.7 cm under top zipper
      center — Options #4–#6 · 13.3 × 3.7 cm dead-center front panel
      lower_right_center — Options #7–#9 · 7.2 × 2.0 cm adjacent to Weatherman mark
    """
    from utils.catalog import resolve_backpack_placement

    place = resolve_backpack_placement(placement)
    place_key = str(place.get("key") or "upper_center")
    by_color = BACKPACK_FRONT_OVERLAYS.get(place_key) or BACKPACK_FRONT_OVERLAYS["upper_center"]
    key = _normalize_fabric_key(fabric_name)
    if "steel" in key:
        slot = by_color.get("steel") or by_color.get("sage")
    elif "black" in key:
        slot = by_color.get("black") or by_color.get("sage")
    else:
        slot = by_color.get("sage") or next(iter(by_color.values()))
    return dict(slot)


def backpack_draw_center(placement: str | None = None) -> tuple[float, float]:
    """PDF-point center for Graphic Sample Option #1 artwork stamp."""
    from utils.catalog import resolve_backpack_placement

    place = resolve_backpack_placement(placement)
    key = str(place.get("key") or "upper_center")
    return BACKPACK_DRAW_CENTERS.get(key, BACKPACK_DRAW_CENTERS["upper_center"])


def backpack_artwork_cm(placement: str | None = None) -> tuple[float, float]:
    """Return (width_cm, height_cm) for the active Venture Dry Pack placement."""
    from utils.catalog import resolve_backpack_placement

    place = resolve_backpack_placement(placement)
    return float(place["width_cm"]), float(place["height_cm"])


def backpack_dim_layout(placement: str | None = None) -> dict[str, Any]:
    """Paula v2 hairline arrow + label anchors for the active placement."""
    from utils.catalog import resolve_backpack_placement

    place = resolve_backpack_placement(placement)
    key = str(place.get("key") or "upper_center")
    return dict(BACKPACK_DIM_LAYOUTS.get(key) or BACKPACK_DIM_LAYOUTS["upper_center"])


def backpack_v2_pdf_path() -> Path | None:
    """Return the first existing Paula Venture Dry Pack v2 PDF path."""
    for path in BACKPACK_V2_PDF_CANDIDATES:
        try:
            if path.is_file() and path.stat().st_size > 1024:
                return path
        except OSError:
            continue
    return None


# Direct (fabric family, placement label) → 0-based page in Paula v2 PDF.
# Pages are complete worksheets — no stamp, tint, or coordinate overlays.
BACKPACK_STATIC_PAGE_MAP: dict[tuple[str, str], int] = {
    # Black (NRF 001)
    ("black", "Upper center"): 0,  # Option #1
    ("black", "Center"): 3,  # Option #4
    ("black", "Lower right center"): 6,  # Option #7
    # Steel Blue
    ("steel", "Upper center"): 1,  # Option #2
    ("steel", "Center"): 4,  # Option #5
    ("steel", "Lower right center"): 7,  # Option #8
    # Sage
    ("sage", "Upper center"): 2,  # Option #3
    ("sage", "Center"): 5,  # Option #6
    ("sage", "Lower right center"): 8,  # Option #9
}

# Legacy placement-only bases (Black pages) — kept for callers/docs.
BACKPACK_PAGE_MAP: dict[str, int] = {
    "Upper center": 0,
    "Center": 3,
    "Lower right center": 6,
}
BACKPACK_PAGE_MAP_BY_KEY: dict[str, int] = {
    "upper_center": 0,
    "center": 3,
    "lower_right_center": 6,
}


def _backpack_fabric_family(fabric_name: str | None) -> str:
    """Normalize fabric name to static-map key: black | steel | sage."""
    key = _normalize_fabric_key(fabric_name)
    if "steel" in key:
        return "steel"
    if "sage" in key:
        return "sage"
    return "black"


def backpack_v2_fabric_offset(fabric_name: str | None) -> int:
    """0=Black, 1=Steel Blue, 2=Sage — derived from BACKPACK_STATIC_PAGE_MAP."""
    return {"black": 0, "steel": 1, "sage": 2}.get(_backpack_fabric_family(fabric_name), 0)


def resolve_backpack_v2_page_index(
    placement: str | None = None,
    fabric_name: str | None = None,
) -> int:
    """0-based page index via BACKPACK_STATIC_PAGE_MAP (fabric × placement).

    Exact Paula Option pages only — no coordinate stamps or canvas tinting.
    """
    from utils.catalog import resolve_backpack_placement

    place = resolve_backpack_placement(placement)
    label = str(place.get("label") or "Upper center").strip()
    fabric = _backpack_fabric_family(fabric_name)
    if (fabric, label) in BACKPACK_STATIC_PAGE_MAP:
        return int(BACKPACK_STATIC_PAGE_MAP[(fabric, label)])
    key = str(place.get("key") or "upper_center")
    base = int(BACKPACK_PAGE_MAP_BY_KEY.get(key, BACKPACK_PAGE_MAP.get(label, 0)))
    return int(base + backpack_v2_fabric_offset(fabric_name))


def hats_pdf_path() -> Path | None:
    """Return the first existing Paula Trek All-Weather Hat PDF path."""
    for path in HAT_PDF_CANDIDATES:
        try:
            if path.is_file() and path.stat().st_size > 1024:
                return path
        except OSError:
            continue
    return None


# Direct (fabric family, placement label) → 0-based page in Hats-Mockups.pdf.
# Base pages stay 1:1 Paula; client logo stamps use HAT_*_OVERLAYS only.
HAT_STATIC_PAGE_MAP: dict[tuple[str, str], int] = {
    # Navy (NRF 411) · Steel Blue inner
    ("navy", "Side view"): 0,
    ("navy", "Front view"): 1,
    # Sage (NRF 311) · Sedona Sage inner
    ("sage", "Side view"): 2,
    ("sage", "Front view"): 3,
    # Bone (NRF 202) · Chocolate inner
    ("bone", "Side view"): 4,
    ("bone", "Front view"): 5,
}

HAT_PAGE_MAP_BY_KEY: dict[str, int] = {
    "side_view": 0,
    "front_view": 1,
}

# Photo mockup sample-artwork boxes (PDF points) — Side/Front × Navy/Sage/Bone.
# Measured from the baked Mubadala circular mark on each Hats-Mockups.pdf page.
# Tech-pack scale is 2.4 cm / 25 mm; photo boxes match the foreshortened on-hat mark.
# cover = baked-mark clear zone (inpaint); box = stamp on solid fabric between vents
# (box may sit slightly off the baked center so the mark clears metal eyelets).
HAT_PHOTO_OVERLAYS: dict[int, dict[str, Any]] = {
    # Navy Side — vents ~688 & ~747; stamp centered ~718,908 on open crown panel
    0: {
        "box": (698.0, 888.0, 40.0, 40.0),
        "cover": (682.0, 862.0, 95.0, 95.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # Navy Front
    1: {
        "box": (618.0, 768.0, 44.0, 44.0),
        "cover": (605.0, 755.0, 72.0, 72.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # Sage Side
    2: {
        "box": (692.0, 874.0, 48.0, 48.0),
        "cover": (680.0, 860.0, 85.0, 85.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # Sage Front
    3: {
        "box": (614.0, 771.0, 40.0, 40.0),
        "cover": (602.0, 758.0, 68.0, 68.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # Bone Side
    4: {
        "box": (693.0, 874.0, 48.0, 48.0),
        "cover": (681.0, 860.0, 85.0, 85.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # Bone Front
    5: {
        "box": (614.0, 771.0, 40.0, 40.0),
        "cover": (602.0, 758.0, 68.0, 68.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
}

# Logo/Graphic Colors block — wipe Paula's three hardcoded chips, stamp active ink.
# Side worksheets (pages 0/2/4) share one Y band; Front (1/3/5) sit ~46 pt lower.
HAT_LOGO_SWATCH_LAYOUTS: dict[str, dict[str, Any]] = {
    "side": {
        "wipe": (56.0, 2035.0, 420.0, 180.0),
        "swatch": (56.4, 2045.7, 85.0, 42.5),
        "label": (161.0, 2040.0, 300.0, 50.0),
        "font_pt": 32.0,
    },
    "front": {
        "wipe": (56.0, 2081.0, 420.0, 180.0),
        "swatch": (56.4, 2092.0, 85.0, 42.5),
        "label": (161.0, 2086.0, 300.0, 50.0),
        "font_pt": 32.0,
    },
}

# Fabric Colors — outer chip only (leave Sedona Sage / Bone inner Paula chips).
# Measured from Hats-Mockups.pdf Sage Side (p2) / Front (p3); Navy/Bone share bands.
HAT_FABRIC_SWATCH_LAYOUTS: dict[str, dict[str, Any]] = {
    "side": {
        "swatch": (56.0, 1817.0, 85.0, 42.0),
    },
    "front": {
        "swatch": (56.0, 1864.0, 85.0, 42.0),
    },
}

# Graphic Sample #1 preview boxes (PDF points) — enlarged 2.4 cm / 25 mm art.
# Side worksheets share one GS plate; Front worksheets share another.
# cover = Paula's OUTER plate (Side ~1049² / Front ~966²). Wiping only the inner
# navy inset left the outer ring visible → nested dual-tone squares on Sage/Bone.
# box = logo stamp inset inside the solid fabric fill.
HAT_GS_OVERLAYS: dict[int, dict[str, Any]] = {
    0: {
        "box": (900.0, 2225.0, 674.0, 674.0),
        "cover": (710.0, 2036.0, 1054.0, 1054.0),
        "erase": "plate",
        "rotate": 0.0,
    },
    1: {
        "box": (935.0, 2263.0, 630.0, 630.0),
        "cover": (765.0, 2093.0, 972.0, 972.0),
        "erase": "plate",
        "rotate": 0.0,
    },
    2: {
        "box": (900.0, 2225.0, 674.0, 674.0),
        "cover": (710.0, 2036.0, 1054.0, 1054.0),
        "erase": "plate",
        "rotate": 0.0,
    },
    3: {
        "box": (935.0, 2263.0, 630.0, 630.0),
        "cover": (765.0, 2093.0, 972.0, 972.0),
        "erase": "plate",
        "rotate": 0.0,
    },
    4: {
        "box": (900.0, 2225.0, 674.0, 674.0),
        "cover": (710.0, 2036.0, 1054.0, 1054.0),
        "erase": "plate",
        "rotate": 0.0,
    },
    5: {
        "box": (935.0, 2263.0, 630.0, 630.0),
        "cover": (765.0, 2093.0, 972.0, 972.0),
        "erase": "plate",
        "rotate": 0.0,
    },
}


def _hat_fabric_family(fabric_name: str | None) -> str:
    """Normalize fabric name to static-map key: navy | sage | bone."""
    key = _normalize_fabric_key(fabric_name)
    if "bone" in key:
        return "bone"
    if "sage" in key:
        return "sage"
    return "navy"


def resolve_hat_page_index(
    placement: str | None = None,
    fabric_name: str | None = None,
) -> int:
    """0-based page index via HAT_STATIC_PAGE_MAP (fabric × placement).

    Returns the Paula worksheet index; logo stamps use ``hat_overlay_slots``.
    """
    from utils.catalog import resolve_hat_placement

    place = resolve_hat_placement(placement)
    label = str(place.get("label") or "Side view").strip()
    fabric = _hat_fabric_family(fabric_name)
    if (fabric, label) in HAT_STATIC_PAGE_MAP:
        return int(HAT_STATIC_PAGE_MAP[(fabric, label)])
    key = str(place.get("key") or "side_view")
    base = int(HAT_PAGE_MAP_BY_KEY.get(key, 0))
    # Fabric pairs: navy=0, sage=+2, bone=+4 within each placement column.
    offset = {"navy": 0, "sage": 2, "bone": 4}.get(fabric, 0)
    return int(base + offset)


def hat_logo_fill_rgb(logo_color_name: str | None) -> tuple[int, int, int] | None:
    """Return hat Logo / graphic color fill for uploaded artwork.

    - White / Black → catalog RGB
    - Full Color Print / Match uploaded art → ``None`` (keep native SVG colors)
    """
    from utils.catalog import is_full_color_logo, logo_color_rgb

    token = " ".join(str(logo_color_name or "").lower().replace("-", " ").split())
    if not token or is_full_color_logo(logo_color_name):
        return None
    return logo_color_rgb(logo_color_name)


def hat_overlay_slots(page_index: int) -> dict[str, dict[str, Any]]:
    """Photo mockup + Graphic Sample stamp slots for a Hats-Mockups.pdf page."""
    idx = int(page_index)
    photo = HAT_PHOTO_OVERLAYS.get(idx) or HAT_PHOTO_OVERLAYS[0]
    gs = HAT_GS_OVERLAYS.get(idx) or HAT_GS_OVERLAYS[0]
    return {"photo": dict(photo), "gs": dict(gs)}


def hat_logo_swatch_layout(page_index: int) -> dict[str, Any]:
    """Active Logo/Graphic Colors chip layout for a hat worksheet page."""
    key = "front" if int(page_index) % 2 == 1 else "side"
    return dict(HAT_LOGO_SWATCH_LAYOUTS[key])


def hat_fabric_swatch_layout(page_index: int) -> dict[str, Any]:
    """Active Fabric Colors outer-chip layout for a hat worksheet page."""
    key = "front" if int(page_index) % 2 == 1 else "side"
    return dict(HAT_FABRIC_SWATCH_LAYOUTS[key])


def ponchos_pdf_path() -> Path | None:
    """Return the first existing Paula Stride Pullover Poncho PDF path."""
    for path in PONCHO_PDF_CANDIDATES:
        try:
            if path.is_file() and path.stat().st_size > 1024:
                return path
        except OSError:
            continue
    return None


# Direct (fabric family, placement label) → 0-based page in Ponchos-Mockups.pdf.
# Base pages stay 1:1 Paula; client logo stamps use PONCHO_*_OVERLAYS only.
PONCHO_STATIC_PAGE_MAP: dict[tuple[str, str], int] = {
    # Navy (NRF 411)
    ("navy", "Front view"): 0,
    ("navy", "Back view"): 1,
    # Sage (NRF 310)
    ("sage", "Front view"): 2,
    ("sage", "Back view"): 3,
    # Bone (NRF 920)
    ("bone", "Front view"): 4,
    ("bone", "Back view"): 5,
    # Chocolate (NRF 201)
    ("chocolate", "Front view"): 6,
    ("chocolate", "Back view"): 7,
}

PONCHO_PAGE_MAP_BY_KEY: dict[str, int] = {
    "front_view": 0,
    "back_view": 1,
}

# Photo mockup sample-artwork boxes (PDF points) — Front/Back × colorways.
# Measured from the baked Mubadala circular mark on each Ponchos-Mockups.pdf page.
# cover is oversized so outer white/navy rings do not leave a ghost disc.
PONCHO_PHOTO_OVERLAYS: dict[int, dict[str, Any]] = {
    # Navy Front — upper-right chest
    0: {
        "box": (433.0, 768.5, 40.0, 40.0),
        "cover": (412.0, 748.0, 84.0, 84.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # Navy Back
    1: {
        "box": (1005.0, 820.0, 115.0, 115.0),
        "cover": (980.0, 795.0, 165.0, 165.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # Sage Front
    2: {
        "box": (434.0, 772.5, 40.0, 40.0),
        "cover": (413.0, 752.0, 84.0, 84.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # Sage Back
    3: {
        "box": (1005.0, 820.0, 115.0, 115.0),
        "cover": (980.0, 795.0, 165.0, 165.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # Bone Front
    4: {
        "box": (434.0, 766.5, 40.0, 40.0),
        "cover": (413.0, 746.0, 84.0, 84.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # Bone Back
    5: {
        "box": (1005.0, 820.0, 115.0, 115.0),
        "cover": (980.0, 795.0, 165.0, 165.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # Chocolate Front
    6: {
        "box": (433.0, 769.5, 40.0, 40.0),
        "cover": (412.0, 749.0, 84.0, 84.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # Chocolate Back
    7: {
        "box": (1005.0, 820.0, 115.0, 115.0),
        "cover": (980.0, 795.0, 165.0, 165.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
}

# Artwork callout card (right column) — wipe the FULL fabric plate so nested navy
# circle rings cannot peek past a tight inset cover.
# Card geometry from Paula: (1436, 625.9, 613.5, 742.4); outer sample ring ~500 pt.
PONCHO_ARTWORK_OVERLAY: dict[str, Any] = {
    "box": (1516.0, 820.0, 453.0, 453.0),
    "cover": (1436.0, 626.0, 614.0, 742.0),
    "erase": "plate",
    "rotate": 0.0,
    "fit_pad": 0.16,
}

# Sizing & Dimensions line-drawing sample (Front worksheets only).
# Back worksheets put the sample inside the Graphic Sample plate instead.
# Wipe uses job fabric (not white) so the transparent mark sits on the poncho body
# with no rectangular backing box.
PONCHO_DRAW_OVERLAYS: dict[int, dict[str, Any]] = {
    0: {
        "box": (1048.0, 2245.0, 56.0, 56.0),
        "cover": (1042.0, 2238.0, 70.0, 70.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.06,
        "wipe": "fabric_circle",
    },
    2: {
        "box": (1048.0, 2245.0, 56.0, 56.0),
        "cover": (1042.0, 2238.0, 70.0, 70.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.06,
        "wipe": "fabric_circle",
    },
    4: {
        "box": (1048.0, 2245.0, 56.0, 56.0),
        "cover": (1042.0, 2238.0, 70.0, 70.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.06,
        "wipe": "fabric_circle",
    },
    6: {
        "box": (1048.0, 2245.0, 56.0, 56.0),
        "cover": (1042.0, 2238.0, 70.0, 70.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.06,
        "wipe": "fabric_circle",
    },
}

# Logo/Graphic Colors block — wipe Paula's three hardcoded chips, stamp active ink.
# Front (even) and Back (odd) share the same Y band on poncho sheets.
PONCHO_LOGO_SWATCH_LAYOUT: dict[str, Any] = {
    "wipe": (56.0, 2015.0, 420.0, 200.0),
    "swatch": (56.4, 2027.0, 85.0, 42.5),
    "label": (161.0, 2022.0, 300.0, 50.0),
    "font_pt": 32.0,
}

# Graphic Sample preview boxes (PDF points) — 7 cm plate on Front; Back plate slightly smaller.
# cover = full navy plate; box = logo stamp inset (avoids fabric-tinted rectangle).
PONCHO_GS_OVERLAYS: dict[int, dict[str, Any]] = {
    # Front worksheets (even)
    0: {
        "box": (1529.0, 2173.0, 180.0, 180.0),
        "cover": (1518.0, 2162.0, 202.0, 202.0),
        "erase": "plate",
        "rotate": 0.0,
    },
    2: {
        "box": (1529.0, 2173.0, 180.0, 180.0),
        "cover": (1518.0, 2162.0, 202.0, 202.0),
        "erase": "plate",
        "rotate": 0.0,
    },
    4: {
        "box": (1529.0, 2173.0, 180.0, 180.0),
        "cover": (1518.0, 2162.0, 202.0, 202.0),
        "erase": "plate",
        "rotate": 0.0,
    },
    6: {
        "box": (1529.0, 2173.0, 180.0, 180.0),
        "cover": (1518.0, 2162.0, 202.0, 202.0),
        "erase": "plate",
        "rotate": 0.0,
    },
    # Back worksheets (odd) — sample sits ON the tech-pack body (not a side plate).
    # wipe=fabric_circle samples local body fill so no catalog-color rect shows.
    # cover oversized past Paula's outer ring (~184 pt) so no ghost circle remains.
    1: {
        "box": (1048.0, 2338.0, 128.0, 128.0),
        "cover": (1012.0, 2300.0, 200.0, 200.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.08,
        "wipe": "fabric_circle",
    },
    3: {
        "box": (1048.0, 2338.0, 128.0, 128.0),
        "cover": (1012.0, 2300.0, 200.0, 200.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.08,
        "wipe": "fabric_circle",
    },
    5: {
        "box": (1048.0, 2338.0, 128.0, 128.0),
        "cover": (1012.0, 2300.0, 200.0, 200.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.08,
        "wipe": "fabric_circle",
    },
    7: {
        "box": (1048.0, 2338.0, 128.0, 128.0),
        "cover": (1012.0, 2300.0, 200.0, 200.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.08,
        "wipe": "fabric_circle",
    },
}


def _poncho_fabric_family(fabric_name: str | None) -> str:
    """Normalize fabric name to static-map key: navy | sage | bone | chocolate."""
    key = _normalize_fabric_key(fabric_name)
    if "chocolate" in key or "choc" in key:
        return "chocolate"
    if "bone" in key:
        return "bone"
    if "sage" in key:
        return "sage"
    return "navy"


def resolve_poncho_page_index(
    placement: str | None = None,
    fabric_name: str | None = None,
) -> int:
    """0-based page index via PONCHO_STATIC_PAGE_MAP (fabric × placement).

    Returns the Paula worksheet index; logo stamps use ``poncho_overlay_slots``.
    """
    from utils.catalog import resolve_poncho_placement

    place = resolve_poncho_placement(placement)
    label = str(place.get("label") or "Front view").strip()
    fabric = _poncho_fabric_family(fabric_name)
    if (fabric, label) in PONCHO_STATIC_PAGE_MAP:
        return int(PONCHO_STATIC_PAGE_MAP[(fabric, label)])
    key = str(place.get("key") or "front_view")
    base = int(PONCHO_PAGE_MAP_BY_KEY.get(key, 0))
    offset = {"navy": 0, "sage": 2, "bone": 4, "chocolate": 6}.get(fabric, 0)
    return int(base + offset)


def poncho_logo_fill_rgb(logo_color_name: str | None) -> tuple[int, int, int] | None:
    """Return poncho Logo / graphic color fill for uploaded artwork.

    - White / Black → catalog RGB
    - Full Color Print / Match uploaded art → ``None`` (keep native SVG colors)
    """
    from utils.catalog import is_full_color_logo, logo_color_rgb

    token = " ".join(str(logo_color_name or "").lower().replace("-", " ").split())
    if not token or is_full_color_logo(logo_color_name):
        return None
    return logo_color_rgb(logo_color_name)


def poncho_overlay_slots(page_index: int) -> dict[str, dict[str, Any]]:
    """Photo mockup + Artwork plate + Graphic Sample (+ Front draw) stamp slots."""
    idx = int(page_index)
    photo = PONCHO_PHOTO_OVERLAYS.get(idx) or PONCHO_PHOTO_OVERLAYS[0]
    gs = PONCHO_GS_OVERLAYS.get(idx) or PONCHO_GS_OVERLAYS[0]
    slots: dict[str, dict[str, Any]] = {
        "photo": dict(photo),
        "artwork": dict(PONCHO_ARTWORK_OVERLAY),
        "gs": dict(gs),
    }
    draw = PONCHO_DRAW_OVERLAYS.get(idx)
    if draw:
        slots["draw"] = dict(draw)
    return slots


def poncho_logo_swatch_layout(page_index: int) -> dict[str, Any]:
    """Active Logo/Graphic Colors chip layout for a poncho worksheet page."""
    _ = page_index
    return dict(PONCHO_LOGO_SWATCH_LAYOUT)


def sun_shirts_pdf_path() -> Path | None:
    """Return the first existing Paula Sun Shirt PDF path."""
    for path in SUN_SHIRT_PDF_CANDIDATES:
        try:
            if path.is_file() and path.stat().st_size > 64:
                return path
        except OSError:
            continue
    return None


# Direct (product_key, fabric family) → 0-based page in Sun-Shirts-Mockups.pdf.
# Base pages stay 1:1 Paula; client logo stamps use SUN_SHIRT_*_OVERLAYS only.
SUN_SHIRT_STATIC_PAGE_MAP: dict[tuple[str, str], int] = {
    # UPF 50+ Hooded Sun Shirt (HS01)
    ("upf_hooded_sun_shirt", "white"): 0,
    ("upf_hooded_sun_shirt", "navy"): 1,
    ("upf_hooded_sun_shirt", "sage"): 2,
    ("upf_hooded_sun_shirt", "river_mist"): 3,
    # Bamboo UPF 20+ Sun Shirt (BS01)
    ("bamboo_sun_shirt", "white"): 4,
    ("bamboo_sun_shirt", "iron_sage"): 5,
    ("bamboo_sun_shirt", "sage"): 5,  # Iron Sage alias
    ("bamboo_sun_shirt", "river_mist"): 6,
    ("bamboo_sun_shirt", "canyon_glow"): 7,
}

# Photo mockup sample-artwork boxes (PDF points) — measured from baked Mubadala mark.
# cover is oversized for bitmap heal; box is the stamp size (~28–30 pt on photo).
SUN_SHIRT_PHOTO_OVERLAYS: dict[int, dict[str, Any]] = {
    # HS01 White — cover hugs the ~28 pt circular mark (avoid flat heal square).
    0: {
        "box": (647.0, 973.0, 28.0, 28.0),
        "cover": (643.0, 969.0, 36.0, 36.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # HS01 Navy
    1: {
        "box": (689.0, 973.0, 28.0, 28.0),
        "cover": (685.0, 969.0, 36.0, 36.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # HS01 Sage
    2: {
        "box": (689.0, 973.0, 28.0, 28.0),
        "cover": (685.0, 969.0, 36.0, 36.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # HS01 River Mist
    3: {
        "box": (689.0, 973.0, 28.0, 28.0),
        "cover": (685.0, 969.0, 36.0, 36.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # BS01 White
    4: {
        "box": (693.0, 986.0, 30.0, 30.0),
        "cover": (689.0, 982.0, 38.0, 38.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # BS01 Iron Sage
    5: {
        "box": (693.0, 986.0, 30.0, 30.0),
        "cover": (689.0, 982.0, 38.0, 38.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # BS01 River Mist
    6: {
        "box": (695.0, 986.0, 30.0, 30.0),
        "cover": (691.0, 982.0, 38.0, 38.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
    # BS01 Canyon Glow
    7: {
        "box": (694.0, 986.0, 30.0, 30.0),
        "cover": (690.0, 982.0, 38.0, 38.0),
        "erase": "photo",
        "rotate": 0.0,
        "fit_pad": 0.04,
    },
}

# Artwork callout card (right column) — wipe FULL fabric plate, stamp client mark.
# Mubadala ink bbox spans ~ (1246,747)–(1747,1246) — left edge sticks past the
# visible plate border (~1350), so cover must start ~1235 (not 1345) or the
# round sample bleeds beside the client stamp.
SUN_SHIRT_ARTWORK_OVERLAY: dict[str, Any] = {
    "box": (1410.0, 780.0, 360.0, 420.0),
    "cover": (1235.0, 620.0, 640.0, 760.0),
    "erase": "plate",
    "rotate": 0.0,
    "fit_pad": 0.18,
}

# Sizing & Dimensions tech-pack sample on the flat drawing (upper left chest).
# Measured per colorway — HS01 White vs Navy/Sage/River Mist shift ~35 pt in X.
# Wipe = local body fabric (not page-white) so navy sheets don't get a white square.
SUN_SHIRT_DRAW_OVERLAYS: dict[int, dict[str, Any]] = {
    # HS01 White
    0: {
        "box": (1179.0, 2275.0, 54.0, 54.0),
        "cover": (1170.0, 2266.0, 72.0, 72.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.06,
        "wipe": "fabric_circle",
    },
    # HS01 Navy
    1: {
        "box": (1214.0, 2277.0, 51.0, 50.0),
        "cover": (1205.0, 2268.0, 70.0, 70.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.06,
        "wipe": "fabric_circle",
    },
    # HS01 Sage
    2: {
        "box": (1212.0, 2275.0, 55.0, 54.0),
        "cover": (1203.0, 2266.0, 72.0, 72.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.06,
        "wipe": "fabric_circle",
    },
    # HS01 River Mist
    3: {
        "box": (1212.0, 2275.0, 55.0, 54.0),
        "cover": (1203.0, 2266.0, 72.0, 72.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.06,
        "wipe": "fabric_circle",
    },
    # BS01 White
    4: {
        "box": (1170.0, 2255.0, 54.0, 54.0),
        "cover": (1161.0, 2246.0, 72.0, 72.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.06,
        "wipe": "fabric_circle",
    },
    # BS01 Iron Sage
    5: {
        "box": (1169.0, 2255.0, 55.0, 54.0),
        "cover": (1160.0, 2246.0, 72.0, 72.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.06,
        "wipe": "fabric_circle",
    },
    # BS01 River Mist
    6: {
        "box": (1170.0, 2255.0, 54.0, 54.0),
        "cover": (1161.0, 2246.0, 72.0, 72.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.06,
        "wipe": "fabric_circle",
    },
    # BS01 Canyon Glow
    7: {
        "box": (1170.0, 2255.0, 54.0, 54.0),
        "cover": (1161.0, 2246.0, 72.0, 72.0),
        "erase": "draw",
        "rotate": 0.0,
        "fit_pad": 0.06,
        "wipe": "fabric_circle",
    },
}

# Logo/Graphic Colors block — wipe Paula's three hardcoded chips, stamp active ink.
# HS01 White (p0) sits lower; other HS01 pages share one band; BS01 another.
SUN_SHIRT_LOGO_SWATCH_LAYOUTS: dict[str, dict[str, Any]] = {
    "hs01_white": {
        "wipe": (56.0, 2095.0, 420.0, 200.0),
        "swatch": (56.4, 2114.0, 85.0, 42.5),
        "label": (161.0, 2109.0, 300.0, 50.0),
        "font_pt": 32.0,
    },
    "hs01": {
        "wipe": (56.0, 2045.0, 420.0, 200.0),
        "swatch": (56.4, 2059.0, 85.0, 42.5),
        "label": (161.0, 2054.0, 300.0, 50.0),
        "font_pt": 32.0,
    },
    "bs01": {
        "wipe": (56.0, 2030.0, 420.0, 200.0),
        "swatch": (56.4, 2045.0, 85.0, 42.5),
        "label": (161.0, 2040.0, 300.0, 50.0),
        "font_pt": 32.0,
    },
}

# Fabric Colors outer chip — HS01 Sage @ y≈1892; BS01 Iron Sage @ y≈1880.
# White pages sit on the same X; Y matches the colorway band above Logo/Graphic.
SUN_SHIRT_FABRIC_SWATCH_LAYOUTS: dict[str, dict[str, Any]] = {
    "hs01_white": {"swatch": (56.0, 1895.0, 85.0, 40.0)},
    "hs01": {"swatch": (56.0, 1892.0, 85.0, 40.0)},
    "bs01": {"swatch": (58.0, 1880.0, 85.0, 40.0)},
}

# Graphic Sample preview (41 × 41 mm) — wipe with the same RGB as the Artwork
# plate (Paula sheet sample), not catalog NRF. Sage NRF 310 catalog (125,154,121)
# is darker than the Artwork/tech-draw body (~145,157,146); matching keeps the
# 41 mm callout color-locked to the main Artwork preview.
SUN_SHIRT_GS_OVERLAYS: dict[int, dict[str, Any]] = {
    idx: {
        "box": (1594.0, 2240.0, 116.0, 116.0),
        "cover": (1588.0, 2234.0, 128.0, 128.0),
        "erase": "plate",
        "rotate": 0.0,
        "fit_pad": 0.08,
        "wipe": "match_artwork",
    }
    for idx in range(8)
}


def _sun_shirt_fabric_family(fabric_name: str | None) -> str:
    """Normalize fabric name to static-map key."""
    key = _normalize_fabric_key(fabric_name)
    if "canyon" in key:
        return "canyon_glow"
    if "river" in key or "mist" in key:
        return "river_mist"
    if "iron" in key and "sage" in key:
        return "iron_sage"
    if "sage" in key:
        return "sage"
    if "navy" in key:
        return "navy"
    if "white" in key:
        return "white"
    return "white"


def _sun_shirt_product_key(product_key: str | None) -> str:
    """Normalize to catalog sun shirt product key."""
    token = " ".join(str(product_key or "").lower().replace("-", " ").split())
    if "bamboo" in token or token in {"bs01", "bamboo_sun_shirt"}:
        return "bamboo_sun_shirt"
    return "upf_hooded_sun_shirt"


def sun_shirt_supports_fabric(
    product_key: str | None,
    fabric_name: str | None,
) -> bool:
    """True when ``SUN_SHIRT_STATIC_PAGE_MAP`` has a page for this product × fabric."""
    product = _sun_shirt_product_key(product_key)
    fabric = _sun_shirt_fabric_family(fabric_name)
    return (product, fabric) in SUN_SHIRT_STATIC_PAGE_MAP


def resolve_sun_shirt_page_index(
    product_key: str | None = None,
    fabric_name: str | None = None,
) -> int:
    """0-based page index via SUN_SHIRT_STATIC_PAGE_MAP (product × fabric).

    Returns the Paula worksheet index; logo stamps use ``sun_shirt_overlay_slots``.
    """
    product = _sun_shirt_product_key(product_key)
    fabric = _sun_shirt_fabric_family(fabric_name)
    if (product, fabric) in SUN_SHIRT_STATIC_PAGE_MAP:
        return int(SUN_SHIRT_STATIC_PAGE_MAP[(product, fabric)])
    # Fallbacks: prefer White page for the active product.
    fallback = (product, "white")
    if fallback in SUN_SHIRT_STATIC_PAGE_MAP:
        return int(SUN_SHIRT_STATIC_PAGE_MAP[fallback])
    return 0 if product == "upf_hooded_sun_shirt" else 4


def sun_shirt_logo_fill_rgb(logo_color_name: str | None) -> tuple[int, int, int] | None:
    """Return sun shirt Logo / graphic color fill for uploaded artwork.

    - White / Black → catalog RGB
    - Full Color Print / Match uploaded art → ``None`` (keep native SVG colors)
    """
    from utils.catalog import is_full_color_logo, logo_color_rgb

    token = " ".join(str(logo_color_name or "").lower().replace("-", " ").split())
    if not token or is_full_color_logo(logo_color_name):
        return None
    return logo_color_rgb(logo_color_name)


def sun_shirt_overlay_slots(page_index: int) -> dict[str, dict[str, Any]]:
    """Photo + Artwork + Graphic Sample + tech-pack draw stamp slots."""
    idx = int(page_index)
    photo = SUN_SHIRT_PHOTO_OVERLAYS.get(idx) or SUN_SHIRT_PHOTO_OVERLAYS[0]
    gs = SUN_SHIRT_GS_OVERLAYS.get(idx) or SUN_SHIRT_GS_OVERLAYS[0]
    slots: dict[str, dict[str, Any]] = {
        "photo": dict(photo),
        "artwork": dict(SUN_SHIRT_ARTWORK_OVERLAY),
        "gs": dict(gs),
    }
    draw = SUN_SHIRT_DRAW_OVERLAYS.get(idx)
    if draw:
        slots["draw"] = dict(draw)
    return slots


def sun_shirt_logo_swatch_layout(page_index: int) -> dict[str, Any]:
    """Active Logo/Graphic Colors chip layout for a sun shirt worksheet page."""
    idx = int(page_index)
    if idx == 0:
        key = "hs01_white"
    elif idx < 4:
        key = "hs01"
    else:
        key = "bs01"
    return dict(SUN_SHIRT_LOGO_SWATCH_LAYOUTS[key])


def sun_shirt_fabric_swatch_layout(page_index: int) -> dict[str, Any]:
    """Active Fabric Colors outer-chip layout for a sun shirt worksheet page."""
    idx = int(page_index)
    if idx == 0:
        key = "hs01_white"
    elif idx < 4:
        key = "hs01"
    else:
        key = "bs01"
    return dict(SUN_SHIRT_FABRIC_SWATCH_LAYOUTS[key])


def _resolve_local_front_photo(*candidates: Path) -> Path | None:
    """Pick the first existing local asset path (never fetches over the network)."""
    for path in candidates:
        try:
            if path.is_file() and path.stat().st_size > 64:
                return path
        except OSError:
            continue
    return None


def _open_local_rgb(path: Path) -> Image.Image:
    """Open a local RGB image; raise FileNotFoundError if unreadable."""
    if not path.is_file():
        raise FileNotFoundError(path)
    with Image.open(path) as src:
        return src.convert("RGB").copy()


def get_base_mockup_image(selected_color: str) -> Image.Image:
    """Load the native backpack front photo for a colorway (case-insensitive).

    Prefers JPEG sidecars when present (lower Cloud RAM), then PNG, then base.
    Never raises — falls back to a solid placeholder if all assets are missing.
    Does not import Streamlit (UI stays decoupled from utils/).
    """
    color_key = str(selected_color or "").lower().strip()
    if "sage" in color_key:
        candidates = (BACKPACK_FRONT_SAGE_JPG, BACKPACK_FRONT_SAGE, BACKPACK_FRONT_BASE)
        label = "backpack_front_sage"
    elif "steel" in color_key or "blue" in color_key:
        candidates = (BACKPACK_FRONT_STEEL_JPG, BACKPACK_FRONT_STEEL, BACKPACK_FRONT_BASE)
        label = "backpack_front_steelblue"
    else:
        candidates = (BACKPACK_FRONT_BASE,)
        label = "backpack_front_base"

    for path in candidates:
        try:
            if path.is_file() and path.stat().st_size > 64:
                with Image.open(path) as src:
                    return src.convert("RGBA").copy()
        except Exception as exc:
            print(f"Could not load asset {path.name}: {exc}", flush=True)
            print(traceback.format_exc(), flush=True)

    print(f"Asset missing for color={selected_color!r} ({label}). Using placeholder.", flush=True)
    _, _, w, h = BACKPACK_FRONT_BOX
    return Image.new("RGBA", (max(8, w), max(8, h)), (160, 160, 160, 255))


def _backpack_front_variant_path(
    fabric_name: str | None,
    fabric_rgb: tuple[int, int, int],
) -> Path | None:
    """Return a local native front photo for Sage / Steel Blue / Black when available."""
    key = _normalize_fabric_key(fabric_name)
    if "steel" in key:
        return _resolve_local_front_photo(BACKPACK_FRONT_STEEL_JPG, BACKPACK_FRONT_STEEL)
    if "sage" in key:
        return _resolve_local_front_photo(BACKPACK_FRONT_SAGE_JPG, BACKPACK_FRONT_SAGE)
    # RGB fallback when UI caption differs from catalog key.
    if fabric_rgb == FABRIC_COLORS.get("Steel Blue"):
        return _resolve_local_front_photo(BACKPACK_FRONT_STEEL_JPG, BACKPACK_FRONT_STEEL)
    if fabric_rgb == FABRIC_COLORS.get("Sage"):
        return _resolve_local_front_photo(BACKPACK_FRONT_SAGE_JPG, BACKPACK_FRONT_SAGE)
    if fabric_rgb == FABRIC_COLORS.get("Black (NRF 001)") or "black" in key:
        return _resolve_local_front_photo(BACKPACK_FRONT_BASE)
    return None


def _uses_native_front(fabric_name: str | None, fabric_rgb: tuple[int, int, int]) -> bool:
    """True when a clean local front photo should replace the worksheet plate.

    Sage / Steel Blue / Black all paste native assets so the baked M13 sample
    mark never ghosts under the client logo.
    """
    key = _normalize_fabric_key(fabric_name)
    if "sage" in key or "steel" in key or "black" in key:
        return True
    if fabric_rgb in {
        FABRIC_COLORS.get("Sage"),
        FABRIC_COLORS.get("Steel Blue"),
        FABRIC_COLORS.get("Black (NRF 001)"),
    }:
        return True
    return False


def _paste_backpack_front_photo(
    page: Image.Image,
    photo: Image.Image | Path,
    *,
    color_hint: str | None = None,
) -> Image.Image:
    """Cover the Front View frame with a native product photo (no tint).

    Accepts a preloaded RGBA/RGB image from ``get_base_mockup_image`` or a Path.
    Never applies ImageChops.multiply / composite / alpha-mask filters.
    """
    out = page.convert("RGBA")
    x, y, w, h = BACKPACK_FRONT_BOX
    if w < 8 or h < 8:
        return out

    load_path: Path | None = photo if isinstance(photo, Path) else None
    try:
        if isinstance(photo, Path):
            if not photo.is_file():
                raise FileNotFoundError(photo)
            rgb = _open_local_rgb(photo)
        else:
            rgb = photo.convert("RGB")
    except (FileNotFoundError, OSError, ValueError) as exc:
        print(f"Renderer Error: cannot open front photo: {exc}", flush=True)
        try:
            rgb = get_base_mockup_image(color_hint or "base").convert("RGB")
            load_path = BACKPACK_FRONT_BASE
        except Exception:
            print("Renderer Error:", traceback.format_exc(), flush=True)
            return out

    # Prefer identity paste when asset is already frame-sized (Cloud-safe path).
    try:
        if rgb.size == (w, h):
            fitted = rgb
        else:
            name = (load_path.name if load_path else (color_hint or "")).lower()
            # Shared upper-center panel lock across Sage / Steel / Black.
            if "sage" in name:
                centering = (0.47, 0.46)
            elif "steel" in name or "blue" in name:
                centering = (0.33, 0.48)
            else:
                # Black base crop — match Sage vertical seat under zipper.
                centering = (0.50, 0.46)
            fitted = ImageOps.fit(
                rgb,
                (w, h),
                method=Image.Resampling.LANCZOS,
                centering=centering,
            )
        out.paste(fitted, (x, y))
    except Exception:
        print("Renderer Error:", traceback.format_exc(), flush=True)
    return out


def tint_with_alpha_mask(
    page: Image.Image,
    fabric_rgb: tuple[int, int, int],
    alpha_mask: Image.Image,
    *,
    mode: str = "photo",
) -> Image.Image:
    """Tint fabric under a static 8-bit mask. No runtime color rejection.

    ``mode="photo"`` multiplies the base photo by a solid fabric fill
    (``ImageChops.multiply``), then ``Image.composite``s over the original with
    the PNG mask — zipper lines and deep shadows stay crisp.
    ``mode="flat"`` paints bag fills to fabric RGB while keeping white paper and
    Canny-detected ink strokes — never a full-page multiply over headers/labels.

    Only the mask bounding box is processed (full-page blends OOM on Cloud).
    """
    page_rgba = page.convert("RGBA")
    try:
        if page_rgba.width < 1 or page_rgba.height < 1:
            return page_rgba

        photo = page_rgba.convert("RGB")
        alpha_img = _match_layer(alpha_mask, photo.size, "L")

        alpha_u8 = np.ascontiguousarray(np.asarray(alpha_img, dtype=np.uint8))
        bbox = _mask_bbox(alpha_u8)
        if bbox is None:
            return page_rgba
        y0, y1, x0, x1 = bbox
        box = (x0, y0, x1, y1)

        if mode == "flat":
            out = np.array(page_rgba, copy=True)
            if out.ndim != 3 or out.shape[2] < 3:
                return page_rgba
            rgb = out[y0:y1, x0:x1, :3].astype(np.float32)
            a = alpha_u8[y0:y1, x0:x1].astype(np.float32) / 255.0
            dst_a = np.array(tuple(int(v) for v in fabric_rgb), dtype=np.float32)
            lum = rgb.mean(axis=2)
            chroma = rgb.max(axis=2) - rgb.min(axis=2)
            # Only charcoal bag fills (~template lum 35–85, low chroma). Leaves
            # white paper, navy headers, and mid-grey UI chrome untinted.
            lum_u8 = np.clip(lum, 0, 255).astype(np.uint8)
            edges = cv2.Canny(lum_u8, 40, 120)
            stroke = cv2.dilate(edges, np.ones((2, 2), np.uint8), iterations=1) > 0
            bag_fill = (
                (a > 0.12)
                & (lum >= 22.0)
                & (lum <= 88.0)
                & (chroma < 42.0)
                & (~stroke)
            )
            w = (a * bag_fill.astype(np.float32))[..., None]
            blended = rgb * (1.0 - w) + dst_a * w
            out[y0:y1, x0:x1, :3] = np.clip(blended, 0, 255).astype(np.uint8)
            return Image.fromarray(out, "RGBA")

        roi = _match_layer(photo.crop(box), (max(1, x1 - x0), max(1, y1 - y0)), "RGB")
        size = roi.size
        mask_roi = _match_layer(alpha_img.crop(box), size, "L")
        fabric = tuple(int(v) for v in fabric_rgb)
        solid = Image.new("RGB", size, fabric)
        # Preserve dark shadows and hardware lines while tinting.
        multiply_layer = ImageChops.multiply(roi, solid)
        multiply_layer = _match_layer(multiply_layer, size, "RGB")
        composited = image_composite(multiply_layer, roi, mask_roi)
        page_rgba.paste(composited.convert("RGB"), (x0, y0))
        return page_rgba
    except Exception:
        print("Renderer Error:", traceback.format_exc(), flush=True)
        return page_rgba


def fabric_swatch_names() -> list[str]:
    return list(FABRIC_COLORS.keys())
