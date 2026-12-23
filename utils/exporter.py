"""Production worksheets built from the official Illustrator PDF.

The Proper Brands x WM Umbrella 2026 sheet is the page template. This module
covers the original Proper marks, stamps the current job logo, and rewrites
header fields. Layout, photography, callouts, and pagination stay untouched.
"""

from __future__ import annotations

import math
import traceback
from datetime import date
from io import BytesIO
from pathlib import Path

from PIL import Image as PILImage
from PIL import ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .catalog import (
    backpack_option_label,
    fabric_sheet_label,
    fabric_sheet_lines,
    is_full_color_logo,
    logo_color_rgb,
    logo_sheet_label,
    product_specs,
    resolve_backpack_placement,
    resolve_hat_placement,
    resolve_poncho_placement,
    resolve_sun_shirt_placement,
    resolve_umbrella_logo_fit,
    style_family,
    umbrella_panel_printable,
)
from .renderer import (
    FABRIC_COLORS,
    HEADER_BG,
    NAVY,
    JobSpec,
    MockupRenderer,
    backpack_artwork_cm,
    backpack_dim_layout,
    backpack_draw_center,
    backpack_logo_fill_rgb,
    backpack_pdf_baked_gs_cover,
    backpack_pdf_draw_center,
    backpack_pdf_front_heal_boxes,
    backpack_pdf_front_heal_slots,
    backpack_pdf_gs_draw_box,
    backpack_v2_pdf_path,
    fit_logo_uniform,
    get_backpack_front_slot,
    get_backpack_pdf_front_slot,
    map_backpack_gs_box_to_front,
    hat_fabric_swatch_layout,
    hat_logo_fill_rgb,
    hat_logo_swatch_layout,
    hat_overlay_slots,
    hats_pdf_path,
    poncho_logo_fill_rgb,
    poncho_logo_swatch_layout,
    poncho_overlay_slots,
    ponchos_pdf_path,
    recolor_bright_ink_inplace,
    shade_color,
    resolve_backpack_v2_page_index,
    resolve_hat_page_index,
    resolve_poncho_page_index,
    resolve_sun_shirt_page_index,
    sun_shirt_fabric_swatch_layout,
    sun_shirt_logo_fill_rgb,
    sun_shirt_logo_swatch_layout,
    sun_shirt_overlay_slots,
    sun_shirt_supports_fabric,
    sun_shirts_pdf_path,
    BACKPACK_PDF_WEATHERMAN_COVER,
)

ROOT = Path(__file__).resolve().parent.parent
OFFICIAL_PDF = ROOT / "assets" / "templates" / "official_worksheet.pdf"
OFFICIAL_PAGES = ROOT / "assets" / "templates" / "official"
TEMPLATE_DPI = 144
SCALE = TEMPLATE_DPI / 72.0  # template pixels per PDF point

_FONT_CANDIDATES = (
    ROOT / "assets" / "fonts",
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/usr/share/fonts/liberation"),
    Path("/usr/share/fonts/truetype/liberation2"),
)
_FONT_DIR = next((p for p in _FONT_CANDIDATES if (p / "LiberationSans-Regular.ttf").exists()), _FONT_CANDIDATES[0])

# Official page numbers (1-based) used for each style.
STYLE_PAGES: dict[str, list[int]] = {
    "walk": [1],
    "trek": [1],
    "travel": [1],
    "collapsible": [1],
    "kids": [1],
    "golf_essential": [2, 3, 4],
    "golf_62": [2, 3, 4],
    "golf_68": [2, 3, 4],
    "venture_dry_pack": [1],
    "trek_all_weather_hat": [1],
    "stride_pullover_poncho": [1],
    "upf_hooded_sun_shirt": [1],
    "bamboo_sun_shirt": [1],
}

# Stick-layout peers that need product-aware Front / closed lifestyle geometry
# (Walk plate photography is the wide curved silhouette; Travel / Kids differ).
# Walk page-1 Panel Sample trap (PDF pts), measured from official/page-1.png.
# Used to wipe the baked grey artwork plate without a synthetic overlay.
WALK_PANEL_POLY: list[tuple[float, float]] = [
    (630.5, 2206.0),
    (1495.0, 2206.0),
    (1678.5, 2956.0),
    (447.0, 2956.0),
]

# Authentic Weatherman studio umbrella assets (white shading base + pixel-exact
# fabric-only mask derived from matching Shopify White/Black studio pairs).
# Handle, shaft, finial tip, button, wrist loop, and reflective trim stay 100%
# unmasked so they remain true photographic black/silver on every fabric color.
UMBRELLA_STUDIO_DIR = ROOT / "assets" / "templates" / "umbrellas"
UMBRELLA_FRONT_WIPE_BOX: tuple[float, float, float, float] = (100.0, 620.0, 980.0, 960.0)
UMBRELLA_FRONT_DEST_BOX: tuple[float, float, float, float] = (160.0, 650.0, 840.0, 860.0)
UMBRELLA_STUDIO_SPECS: dict[str, dict] = {
    "travel": {
        "asset": "travel",
        # In 1200x1153 studio asset pixel coordinates
        "canopy_center": (600.0, 198.0),
        "canopy_px_per_cm": 9.7,
        "canopy_max_box": (270.0, 110.0),
        "sleeve_box": (405.0, 930.0, 240.0, 42.0),
    },
    "trek": {
        "asset": "trek",
        # In 1200x1165 studio asset pixel coordinates (below y=151 double-canopy vent)
        "canopy_center": (600.0, 260.0),
        "canopy_px_per_cm": 10.0,
        "canopy_max_box": (300.0, 130.0),
        "sleeve_box": (345.0, 1030.0, 350.0, 44.0),
    },
    "collapsible": {
        "asset": "trek",
        "canopy_center": (600.0, 260.0),
        "canopy_px_per_cm": 10.0,
        "canopy_max_box": (300.0, 130.0),
        "sleeve_box": (345.0, 1030.0, 350.0, 44.0),
    },
    "walk": {
        "asset": "walk",
        # In 1200x1235 studio asset pixel coordinates (below y=195 double-canopy vent)
        "canopy_center": (600.0, 322.0),
        "canopy_px_per_cm": 9.2,
        "canopy_max_box": (310.0, 155.0),
        "sleeve_box": (510.0, 1108.0, 330.0, 42.0),
    },
    "kids": {
        "asset": "walk",
        "canopy_center": (600.0, 322.0),
        "canopy_px_per_cm": 9.2,
        "canopy_max_box": (310.0, 155.0),
        "sleeve_box": (510.0, 1108.0, 330.0, 42.0),
    },
}

# Legacy geometry override map kept empty for compatibility.
UMBRELLA_GEOMETRY_OVERRIDE: dict[str, dict[str, tuple[float, float, float, float]]] = {}

# Page-1 Top View schematic (PDF pts) — protect full octagon + WM callout from
# fabric recolor / restore ink (octagon bottom is y≈1369, WM label ends y≈1479).
UMBRELLA_TOPVIEW_REGION: tuple[float, float, float, float] = (1160.0, 620.0, 860.0, 900.0)
# Closing-strap mid-grey plates only (do not include WM — that sits on south seams).
UMBRELLA_TOPVIEW_STRAP_WIPES: tuple[tuple[float, float, float, float], ...] = (
    (1525.0, 785.0, 110.0, 30.0),
    (1525.0, 868.0, 105.0, 30.0),
)
# Thin navy hairlines redrawn after strap-fill wipe (x, y, length_pt).
UMBRELLA_TOPVIEW_STRAP_HAIRLINES: tuple[tuple[float, float, float], ...] = (
    (1535.5, 799.5, 85.0),
    (1535.5, 883.5, 78.0),
)
# Tight cover over the baked dark-grey Company Logo trapezoid inside the 3 o'clock
# canopy segment on official/page-1.png (PDF pts: x, y, w, h). Separated from all
# four black panel seams by a clean white gap.
UMBRELLA_TOPVIEW_LOGO_GORE_BOUNDS: tuple[float, float, float, float] = (
    1783.0,
    952.0,
    54.0,
    243.0,
)
# Symmetrical placement highlight inside the 3 o'clock canopy panel (PDF pts).
# Matches the octagon's 22.5° gore angle with ~5 pt uniform margin to all seams.
UMBRELLA_TOPVIEW_LOGO_HIGHLIGHT_POLY: tuple[tuple[float, float], ...] = (
    (1786.5, 980.0),
    (1833.5, 960.5),
    (1833.5, 1185.5),
    (1786.5, 1166.0),
)
# Subtle light-navy tint for the Company Logo placement zone on white/light canopies.
UMBRELLA_TOPVIEW_LOGO_HIGHLIGHT_FILL: tuple[int, int, int] = (224, 228, 242)
# Navy callout dot + horizontal leader segment inside the 3 o'clock segment (PDF pts).
UMBRELLA_TOPVIEW_LOGO_DOT: tuple[float, float, float] = (1825.5, 1072.25, 3.75)
UMBRELLA_TOPVIEW_LOGO_LEADER_X1: float = 1842.0

PAGE_TITLES: dict[int, str] = {
    1: "Walk",
    2: "Golf",
    3: "Graphic sizing",
    4: "Sleeve",
    5: "Sleeve Design",
}

BACKPACK_TITLES: dict[int, str] = {
    1: "Venture Dry Pack",
}

HAT_TITLES: dict[int, str] = {
    1: "Trek All-Weather Hat",
}

PONCHO_TITLES: dict[int, str] = {
    1: "Stride Pullover Poncho",
}

SUN_SHIRT_TITLES: dict[str, str] = {
    "upf_hooded_sun_shirt": "UPF 50+ Hooded Sun Shirt",
    "bamboo_sun_shirt": "Bamboo UPF 20+ Sun Shirt",
}

# Venture Dry Pack (style 40002) — M13 backpack worksheet, same page size as Walk.
def _cm_box(center_x: float, center_y: float, width_cm: float, height_cm: float) -> tuple[float, float, float, float]:
    """PDF-point box centered on a worksheet anchor (72 pt/in)."""
    w = width_cm / 2.54 * 72.0
    h = height_cm / 2.54 * 72.0
    return (center_x - w / 2.0, center_y - h / 2.0, w, h)


def _aspect_fit_box(
    outer: tuple[float, float, float, float],
    aspect: float,
) -> tuple[float, float, float, float]:
    """Largest axis-aligned box with ``aspect`` (w/h) centered inside ``outer``."""
    x, y, w, h = (float(v) for v in outer)
    if w < 1.0 or h < 1.0 or aspect <= 1e-6:
        return (x, y, w, h)
    if (w / h) > aspect:
        nh = h
        nw = h * aspect
    else:
        nw = w
        nh = w / aspect
    return (x + (w - nw) / 2.0, y + (h - nh) / 2.0, nw, nh)


# Venture Dry Pack artwork bounds — defaults to upper_center (Options #1–#3).
# Active placement dims are resolved per job in _compose_page.
_BACKPACK_ART_W_CM = 13.3
_BACKPACK_ART_H_CM = 3.7
_BACKPACK_DRAW_CENTER = backpack_draw_center("upper_center")
_BACKPACK_DRAW_BOX = _cm_box(*_BACKPACK_DRAW_CENTER, _BACKPACK_ART_W_CM, _BACKPACK_ART_H_CM)
_dx, _dy, _dw, _dh = _BACKPACK_DRAW_BOX
# Generous cover so baked sample marks are fully cleared for either placement.
_BACKPACK_DRAW_COVER = (_dx - 55.0, _dy - 45.0, _dw + 110.0, _dh + 90.0)

# Paula navy project-chip rectangle (shared geometry on Venture + Hat worksheets).
_PAULA_HEADER_CHIP = (1309.0, 59.5, 596.0, 152.5)
# Top-right "PRODUCTION WORKSHEET" + sheet number badge (removed per Paula review).
_PAULA_WORKSHEET_BADGE = (1910.0, 48.0, 175.0, 185.0)

BACKPACK_PAGE_SPEC: dict[int, dict] = {
    1: {
        "size_pts": (2125.98, 3259.84),
        "logos": [
            # Front-view photo — kept for spec parity; live stamps use
            # BACKPACK_PDF_FRONT_OVERLAYS via _pdf_overlay_backpack_client_logos.
            {
                "box": (556.5, 930.0, 135.0, 32.0),
                "cover": (400, 790, 400, 280),
                "erase": "photo",
                "rotate": -15.0,
            },
            # Artwork callout — full plate edge-to-edge solid fabric (no letterbox bands).
            {
                "box": (1286, 922, 420, 180),
                "cover": (1189, 630, 614, 742.5),
                "erase": "artwork",
                "crisp": True,
                "fit_pad": 0.14,
            },
            # Front-view line drawing — wipe baked sample plate into continuous fabric.
            {
                "box": _BACKPACK_DRAW_BOX,
                "cover": _BACKPACK_DRAW_COVER,
                "erase": "none",
                "clear_default": True,
            },
        ],
        # Cleared to HEADER_BG — do not paint a navy client chip over Paula.
        "chip": _PAULA_HEADER_CHIP,
        "clear_chip": True,
        "header_fields": {
            "request_date": (1105, 42, 195, 42),
            "last_update": (1105, 90, 195, 42),
            "project_owner": (1105, 138, 195, 42),
            "print_order": (1105, 186, 195, 42),
        },
        # Higher lum unused for backpack (mask path); kept for umbrella parity docs.
        "recolor_masks": True,
        "colors": {
            "logo_swatch": (56, 2060, 90, 56),
            "logo_label": (160, 2055, 420, 66),
            "fabric_swatch": (56, 1882, 90, 56),
            "fabric_label": (160, 1876, 420, 66),
            "font_pt": 32,
            "font_bold": True,
        },
    },
}

# Trek All-Weather Hat — header overlays on Hats-Mockups.pdf (logos use hat_overlay_slots).
HAT_PAGE_SPEC: dict[int, dict] = {
    1: {
        "size_pts": (2125.98, 3259.84),
        "chip": _PAULA_HEADER_CHIP,
        "clear_chip": True,
        "header_fields": {
            "request_date": (1110, 40, 185, 40),
            "last_update": (1110, 88, 185, 40),
            "project_owner": (1110, 136, 185, 40),
            "print_order": (1110, 184, 185, 40),
        },
        "worksheet_number": "3",
        # Below WORKSHEET label (y≈117); do not wipe PRODUCTION/WORKSHEET text.
        "worksheet_number_box": (1998.0, 120.0, 70.0, 100.0),
        "worksheet_number_pt": 93.0,
    },
}

# Stride Pullover Poncho — header overlays on Ponchos-Mockups.pdf (logos use poncho_overlay_slots).
PONCHO_PAGE_SPEC: dict[int, dict] = {
    1: {
        "size_pts": (2125.98, 3259.84),
        "chip": _PAULA_HEADER_CHIP,
        "clear_chip": True,
        # Poncho sheet has Request Date / Last Update / Project owner only (no Print Order).
        "header_fields": {
            "request_date": (1105, 52, 185, 42),
            "last_update": (1105, 100, 185, 42),
            "project_owner": (1105, 148, 185, 42),
        },
        "worksheet_number": "4",
        "worksheet_number_box": (1998.0, 120.0, 70.0, 100.0),
        "worksheet_number_pt": 93.0,
    },
}

# Sun Shirts — header overlays on Sun-Shirts-Mockups.pdf (logos use sun_shirt_overlay_slots).
SUN_SHIRT_PAGE_SPEC: dict[int, dict] = {
    1: {
        "size_pts": (2125.98, 3259.84),
        "chip": _PAULA_HEADER_CHIP,
        "clear_chip": True,
        "header_fields": {
            "request_date": (1105, 42, 195, 42),
            "last_update": (1105, 90, 195, 42),
            "project_owner": (1105, 138, 195, 42),
            "print_order": (1105, 186, 195, 42),
        },
        "worksheet_number": "5",
        "worksheet_number_box": (1998.0, 120.0, 70.0, 100.0),
        "worksheet_number_pt": 93.0,
    },
}

# Coordinates are PDF points at 72 dpi (page-1 = 2126×3260, golf = 2126×3544).
# `box` is the fitted logo; `cover` is inpainted so original ink leaves no patch.
PAGE_SPEC: dict[int, dict] = {
    1: {
        "size_pts": (2125.98, 3259.84),
        "logos": [
            # Front canopy: heal original Proper (glyphs + bevels) after recolor.
            {"box": (485, 860, 176, 42), "cover": (475, 852, 200, 58), "erase": "photo"},
            # Closed-sleeve wordmark — clone neighboring fabric after recolor (no rectangle).
            # Box/cover stop short of the tip/ferrule so the stamp stays on sleeve fabric.
            {"box": (620, 1410, 150, 24), "cover": (510, 1380, 400, 85), "erase": "sleeve"},
            # Flat panel sample — stamp in Paula's designated printable band.
            # Cover clears baked Proper + Weatherman only; trap body is recolored
            # so outer borders and width/height dimension callouts stay intact.
            {
                "box": (800, 2518, 524, 110),
                # Cover starts ~8pt left of the trap ink so gray-edge crumbs
                # from the baked mark cannot survive outside the wipe.
                "cover": (752, 2488, 620, 220),
                "erase": "flat",
                "fit_pad": 0.14,
                "crisp": True,
                "crisp_threshold": 160,
                # Full trap — clears Paula/Walk baked grey artwork plate.
                "panel_poly": WALK_PANEL_POLY,
            },
        ],
        "panel_poly": WALK_PANEL_POLY,
        "chip": (1300, 50, 618, 168),
        "clear_chip": True,
        "panels_label_box": (832.0, 80.0, 266.0, 52.0),
        "panels_label_x": 838.0,
        "header_fields": {
            "request_date": (1105, 45, 440, 38),
            "last_update": (1105, 92, 440, 38),
            "project_owner": (1105, 140, 440, 38),
            "print_order": (1105, 187, 460, 38),
        },
        # Baked Paula page-1 header is Walk / Automatic Umbrella / 11005.
        # Stick-layout peers (Trek, Travel, …) share this plate — wipe ONCE with
        # header tint and rewrite in official Weatherman fonts (Lexend SemiBold + Barlow Regular).
        "product_identity": {
            "wipe_box": (316.0, 26.0, 520.0, 204.0),
            "title": (321.2, 33.8, 460.0, 83.5),
            "subtitle": (321.2, 114.0, 500.0, 52.0),
            "style": (321.2, 168.0, 420.0, 52.0),
            "title_font": "Lexend-SemiBold.ttf",
            "subtitle_font": "Barlow-Regular.ttf",
            "style_font": "Barlow-Regular.ttf",
            "title_pt": 63.0,
            "subtitle_pt": 44.5,
            "style_pt": 44.5,
        },
        # Baked Walk Panel Sample callouts (26.5 / 21.6 / 6 / 10 / 43.5).
        # Page-1 umbrellas now draw the full vector Panel Sample dynamically.
        "panel_dim_callouts": {
            "font_pt": 32.0,
            "font": "Barlow-Regular.ttf",
        },
        "colors": {
            "logo_swatch": (59, 1872, 100, 48),
            "logo_label": (160, 1866, 448, 60),
            "fabric_swatch": (629, 1872, 100, 48),
            "fabric_label": (730, 1866, 650, 60),
            "font": "Barlow-Regular.ttf",
            "font_pt": 28,
        },
    },
    2: {
        "size_pts": (2125.98, 3543.84),
        "logos": [
            {"box": (920, 2344, 292, 80), "cover": (900, 2320, 332, 128), "erase": "ink"},
            # Closed / horizontal sleeve wordmark — heal pale ink after recolor.
            {"box": (1248, 3198, 210, 44), "cover": (1190, 3175, 275, 80), "erase": "sleeve"},
        ],
        # Protect Golf Top View schematic, finial tip, shaft, open handle, and closed sleeve handle/tip.
        "recolor_exclude_regions": [
            (790.0, 480.0, 1180.0, 1400.0),
            (1045.0, 1980.0, 48.0, 78.0),
            (1020.0, 2498.0, 92.0, 585.0),
            (405.0, 3180.0, 52.0, 95.0),
            (1515.0, 3180.0, 175.0, 100.0),
        ],
        "chip": (1300, 50, 618, 168),
        "panels_label_box": (842.0, 80.0, 266.0, 52.0),
        "panels_label_x": 848.0,
        "product_identity": {
            "wipe_box": (316.0, 26.0, 515.0, 204.0),
            "title": (321.2, 33.8, 460.0, 83.5),
            "subtitle": (321.2, 114.0, 500.0, 52.0),
            "style": (321.2, 168.0, 420.0, 52.0),
            "title_font": "Lexend-SemiBold.ttf",
            "subtitle_font": "Barlow-Regular.ttf",
            "style_font": "Barlow-Regular.ttf",
            "title_pt": 63.0,
            "subtitle_pt": 42.0,
            "style_pt": 42.0,
        },
        "header_fields": {
            "request_date": (1105, 45, 440, 38),
            "last_update": (1105, 92, 440, 38),
            "project_owner": (1105, 140, 440, 38),
            "print_order": (1105, 187, 460, 38),
        },
    },
    3: {
        "size_pts": (2125.98, 3543.84),
        "logos": [
            {
                "box": (790, 2460, 560, 140),
                "cover": (732, 2430, 676, 220),
                "erase": "flat",
                "fit_pad": 0.14,
                "crisp": True,
                "crisp_threshold": 160,
            },
        ],
        "chip": (1300, 50, 618, 168),
        "panels_label_box": (842.0, 80.0, 266.0, 52.0),
        "panels_label_x": 848.0,
        "product_identity": {
            "wipe_box": (316.0, 26.0, 515.0, 204.0),
            "title": (321.2, 33.8, 460.0, 83.5),
            "subtitle": (321.2, 114.0, 500.0, 52.0),
            "style": (321.2, 168.0, 420.0, 52.0),
            "title_font": "Lexend-SemiBold.ttf",
            "subtitle_font": "Barlow-Regular.ttf",
            "style_font": "Barlow-Regular.ttf",
            "title_pt": 63.0,
            "subtitle_pt": 42.0,
            "style_pt": 42.0,
        },
        "header_fields": {
            "request_date": (1105, 45, 440, 38),
            "last_update": (1105, 92, 440, 38),
            "project_owner": (1105, 140, 440, 38),
            "print_order": (1105, 187, 460, 38),
        },
        "panel_dim_callouts": {
            "font_pt": 24.0,
            "font": "Barlow-Regular.ttf",
            # Keep clear of the Golf flat-panel stamp box (790, 2460, 560, 140).
            "stamped_size": {
                "box": (118.0, 2395.0, 560.0, 32.0),
                "rotate": 0,
                "kind": "stamped",
                "anchor": "lm",
            },
            "printable_limits": {
                "box": (118.0, 2625.0, 620.0, 32.0),
                "rotate": 0,
                "kind": "printable",
                "anchor": "lm",
            },
        },
        "colors": {
            "logo_swatch": (118, 667, 80, 36),
            "logo_label": (206, 663, 280, 42),
            "fabric_swatch": (118, 506, 72, 35),
            "fabric_label": (206, 502, 320, 42),
            "font": "Barlow-Regular.ttf",
            "font_pt": 20,
        },
    },
    4: {
        "size_pts": (2125.98, 3543.84),
        "logos": [
            {"box": (610, 2440, 130, 360), "rotate": 90, "erase": "ink"},
            {"box": (1336, 2440, 130, 360), "rotate": 90, "erase": "ink"},
        ],
        # Protect Golf Left/Right View black handles and dimension callout arrows from fabric recolor.
        "recolor_exclude_regions": [
            (200.0, 3015.0, 620.0, 470.0),
            (450.0, 2250.0, 120.0, 820.0),
        ],
        "chip": (1300, 50, 618, 168),
        "panels_label_box": (842.0, 80.0, 266.0, 52.0),
        "panels_label_x": 848.0,
        "product_identity": {
            "wipe_box": (316.0, 26.0, 515.0, 204.0),
            "title": (321.2, 33.8, 460.0, 83.5),
            "subtitle": (321.2, 114.0, 500.0, 52.0),
            "style": (321.2, 168.0, 420.0, 52.0),
            "title_font": "Lexend-SemiBold.ttf",
            "subtitle_font": "Barlow-Regular.ttf",
            "style_font": "Barlow-Regular.ttf",
            "title_pt": 63.0,
            "subtitle_pt": 42.0,
            "style_pt": 42.0,
        },
        "header_fields": {
            "request_date": (1105, 45, 440, 38),
            "last_update": (1105, 92, 440, 38),
            "project_owner": (1105, 140, 440, 38),
            "print_order": (1105, 187, 460, 38),
        },
        "colors": {
            "logo_swatch": (1738, 860, 80, 36),
            "logo_label": (1826, 855, 250, 42),
            "fabric_swatch": (1739, 699, 71, 34),
            "fabric_label": (1826, 694, 250, 42),
            "font": "Barlow-Regular.ttf",
            "font_pt": 20,
        },
    },
    5: {
        "size_pts": (2125.98, 3259.84),
        "logos": [],
        "chip": (1300, 50, 618, 168),
        "clear_chip": True,
        "panels_label_box": (832.0, 80.0, 266.0, 52.0),
        "panels_label_x": 838.0,
        "header_fields": {
            "request_date": (1105, 45, 440, 38),
            "last_update": (1105, 92, 440, 38),
            "project_owner": (1105, 140, 440, 38),
            "print_order": (1105, 187, 460, 38),
        },
        "product_identity": {
            "wipe_box": (316.0, 26.0, 520.0, 204.0),
            "title": (321.2, 33.8, 460.0, 83.5),
            "subtitle": (321.2, 114.0, 500.0, 52.0),
            "style": (321.2, 168.0, 420.0, 52.0),
            "title_font": "Lexend-SemiBold.ttf",
            "subtitle_font": "Barlow-Regular.ttf",
            "style_font": "Barlow-Regular.ttf",
            "title_pt": 63.0,
            "subtitle_pt": 44.5,
            "style_pt": 44.5,
        },
        "colors": {
            "fabric_swatch": (100, 640, 100, 48),
            "fabric_label": (215, 634, 520, 60),
            "logo_swatch": (100, 792, 100, 48),
            "logo_label": (215, 786, 520, 60),
            "font": "Barlow-Regular.ttf",
            "font_pt": 28,
        },
    },
}


def worksheet_filename(client: str, year: int | None = None, family: str = "umbrella") -> str:
    year = year or date.today().year
    safe = " ".join(client.strip().split()) or "Client"
    kind = {
        "backpack": "Backpack",
        "hat": "Hat",
        "poncho": "Poncho",
        "sun_shirt": "Sun Shirt",
    }.get(family, "Umbrella")
    return f"{safe} x WM {kind} {year} Mockup Designs.pdf"


def _font(bold: bool, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    name = "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf"
    path = _FONT_DIR / name
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        return ImageFont.load_default()


def _named_font(filename: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a vendored face from ``assets/fonts/``, falling back to Liberation Sans."""
    for folder in (ROOT / "assets" / "fonts", _FONT_DIR):
        path = folder / filename
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    return _font(False, size)


def _pts(box: tuple[float, ...]) -> tuple[int, ...]:
    return tuple(int(round(v * SCALE)) for v in box)


def _trim_mark(mark: PILImage.Image) -> PILImage.Image:
    bbox = mark.getchannel("A").getbbox()
    return mark.crop(bbox) if bbox else mark


def _strip_mark_backdrop(mark: PILImage.Image) -> PILImage.Image:
    """Drop a solid dark plate behind the mark when contrasting light ink is inside."""
    import numpy as np

    arr = np.array(mark.convert("RGBA"))
    rgb = arr[:, :, :3].astype(np.float32)
    alpha = arr[:, :, 3]
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    opaque = alpha > 200
    if not opaque.any():
        return mark
    bright = opaque & (lum > 160)
    dark_plate = opaque & (lum < 80)
    # Only strip dark plate if there is BOTH a large dark background container AND bright glyphs inside
    if (
        bright.any()
        and dark_plate.any()
        and float(bright.sum()) > 50
        and float(dark_plate.mean()) > 0.18
        and float(dark_plate.sum()) > 400
    ):
        arr[dark_plate, 3] = 0
        out = PILImage.fromarray(arr, "RGBA")
        bbox = out.getchannel("A").getbbox()
        return out.crop(bbox) if bbox else out
    return mark


def _recolor_ink(mark: PILImage.Image, rgb: tuple[int, int, int]) -> PILImage.Image:
    import numpy as np

    arr = np.array(mark.convert("RGBA"))
    ink = arr[:, :, 3] > 0
    arr[ink, 0] = int(rgb[0])
    arr[ink, 1] = int(rgb[1])
    arr[ink, 2] = int(rgb[2])
    return PILImage.fromarray(arr)


def _pt_xy(x: float, y: float) -> tuple[int, int]:
    return int(round(x * SCALE)), int(round(y * SCALE))


def _outline_mark(
    mark: PILImage.Image,
    outline: tuple[int, int, int],
    width_px: int,
    fill: bool = True,
) -> PILImage.Image:
    """Stroke glyph edges. If fill is False, only the perimeter is drawn."""
    import cv2
    import numpy as np

    width_px = max(1, int(width_px))
    pad = width_px + 1
    src = mark.convert("RGBA")
    canvas = PILImage.new("RGBA", (src.width + pad * 2, src.height + pad * 2), (0, 0, 0, 0))
    canvas.paste(src, (pad, pad), src)
    arr = np.array(canvas)
    alpha = arr[:, :, 3]
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    dilated = cv2.dilate(alpha, kernel, iterations=max(1, width_px))
    ring = cv2.subtract(dilated, alpha)
    out = np.zeros_like(arr)
    out[:, :, 0] = int(outline[0])
    out[:, :, 1] = int(outline[1])
    out[:, :, 2] = int(outline[2])
    out[:, :, 3] = ring
    stroked = PILImage.fromarray(out)
    if fill:
        stroked.alpha_composite(canvas)
    return stroked


class WorksheetExporter:
    """Stamp a job onto the official Weatherman production-worksheet pages."""

    def __init__(self, renderer: MockupRenderer | None = None) -> None:
        self.renderer = renderer or MockupRenderer(px_per_cm=24.0)
        self._pages: dict[tuple[str, int], PILImage.Image] = {}

    def _job_family(self, job: JobSpec) -> str:
        """Resolve product family; prefer explicit job.family, else catalog styles.

        Product keys win when they disagree with a stale default ``umbrella``
        family so Poncho/Hat/Backpack never route to the Walk umbrella sheet.
        """
        for key in job.product_keys:
            fam = style_family(key)
            if fam != "umbrella":
                return fam
        fam = str(getattr(job, "family", None) or "").strip()
        if fam in {"backpack", "hat", "poncho", "sun_shirt", "umbrella"}:
            return fam
        return "umbrella"

    def _page_spec(self, family: str, page_no: int) -> dict:
        if family == "backpack":
            return BACKPACK_PAGE_SPEC[page_no]
        if family == "hat":
            return HAT_PAGE_SPEC.get(page_no) or HAT_PAGE_SPEC[1]
        if family == "poncho":
            return PONCHO_PAGE_SPEC.get(page_no) or PONCHO_PAGE_SPEC[1]
        if family == "sun_shirt":
            return SUN_SHIRT_PAGE_SPEC.get(page_no) or SUN_SHIRT_PAGE_SPEC[1]
        return PAGE_SPEC[page_no]

    def _page_title(self, family: str, page_no: int) -> str:
        if family == "backpack":
            return BACKPACK_TITLES.get(page_no, f"Page {page_no}")
        if family == "hat":
            return HAT_TITLES.get(page_no, f"Page {page_no}")
        if family == "poncho":
            return PONCHO_TITLES.get(page_no, f"Page {page_no}")
        if family == "sun_shirt":
            return SUN_SHIRT_TITLES.get(
                "upf_hooded_sun_shirt" if page_no == 1 else "bamboo_sun_shirt",
                "Sun Shirt",
            )
        return PAGE_TITLES.get(page_no, f"Page {page_no}")

    def _pages_for_style(self, key: str, job: JobSpec) -> list[int]:
        """Resolve worksheet pages for ``key``, honoring optional sleeve toggle."""
        pages = list(STYLE_PAGES.get(key, []))
        if style_family(key) != "umbrella":
            return pages
        include_sleeve = bool(getattr(job, "include_sleeve", False))
        if pages == [1]:
            return [1, 5] if include_sleeve else [1]
        if 4 in pages and not include_sleeve:
            return [p for p in pages if p != 4]
        return pages

    def _umbrella_page_title(self, product_key: str, page_no: int) -> str:
        """Page tab / export label from the selected style, not the baked Walk plate."""
        spec = product_specs().get(product_key) or {}
        name = str(spec.get("display_name") or "").strip()
        if page_no == 1 and name:
            return name
        if page_no == 5:
            return f"{name} — Sleeve" if name else "Sleeve Design"
        if page_no == 2 and name:
            return name
        return PAGE_TITLES.get(page_no, f"Page {page_no}")

    def _sun_shirt_page_title(self, product_key: str) -> str:
        return SUN_SHIRT_TITLES.get(product_key) or (
            str((product_specs().get(product_key) or {}).get("display_name") or "Sun Shirt")
        )

    def _template(self, page_no: int, family: str = "umbrella") -> PILImage.Image:
        # Virtual Page 5 (Umbrella Sleeve Design) shares Page 1's header canvas.
        src_page = 1 if (family == "umbrella" and page_no == 5) else page_no
        key = (family, src_page)
        if key not in self._pages:
            if family == "backpack":
                path = OFFICIAL_PAGES / "backpack" / f"page-{src_page}.png"
            else:
                path = OFFICIAL_PAGES / f"page-{src_page}.png"
            if not path.exists():
                raise FileNotFoundError(
                    f"Official worksheet page missing: {path}. "
                    "Place the Illustrator PDF at assets/templates/official_worksheet.pdf "
                    f"and rasterize with: pdftoppm -png -r {TEMPLATE_DPI} ..."
                )
            self._pages[key] = PILImage.open(path).convert("RGBA")
        return self._pages[key].copy()

    def page_plan(self, job: JobSpec) -> list[tuple[int, str]]:
        """Official worksheet pages that will be included for the selected styles."""
        family = self._job_family(job)
        if family == "sun_shirt":
            keys = [k for k in job.product_keys if style_family(k) == "sun_shirt"]
            matched = [
                k for k in keys if sun_shirt_supports_fabric(k, job.fabric_name)
            ]
            keys = matched or keys[:1]
            return [
                (i + 1, self._sun_shirt_page_title(key))
                for i, key in enumerate(keys)
            ]
        seen: set[tuple[str, int]] = set()
        plan = []
        for key in job.product_keys:
            for page_no in self._pages_for_style(key, job):
                dedup_key = (
                    (key, page_no)
                    if (family == "umbrella" and page_no in {1, 5})
                    else ("", page_no)
                )
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)
                title = (
                    self._umbrella_page_title(key, page_no)
                    if family == "umbrella"
                    else self._page_title(family, page_no)
                )
                plan.append((page_no, title))
        return plan

    def iter_job_pages(
        self,
        job: JobSpec,
        logo: PILImage.Image | None,
    ):
        """Yield (page_no, title, stamped official page) for the selected styles."""
        mark = None
        if logo is not None:
            fill = None
            if not is_full_color_logo(job.logo_color_name):
                fill = logo_color_rgb(job.logo_color_name)
            # Hard edges kill soft SVG AA that reads as a white halo on fabric.
            mark = self.renderer.prepare_logo(
                logo, job.resolved_knockout(), fill_rgb=fill, hard_edge=True
            )
        family = self._job_family(job)
        seen: set[tuple[str, int]] = set()
        for key in job.product_keys:
            for page_no in self._pages_for_style(key, job):
                dedup_key = (
                    (key, page_no)
                    if (family == "umbrella" and page_no in {1, 5})
                    else ("", page_no)
                )
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)
                title = (
                    self._umbrella_page_title(key, page_no)
                    if family == "umbrella"
                    else self._page_title(family, page_no)
                )
                yield page_no, title, self._compose_page(
                    page_no, job, mark, family=family, product_key=key
                )

    def preview_jpegs(
        self,
        job: JobSpec,
        logo: PILImage.Image | None,
        *,
        max_width: int = 1400,
        quality: int = 88,
    ) -> list[tuple[str, bytes]]:
        """Official stamped pages, scaled for the on-screen proof."""
        family = self._job_family(job)
        if family == "backpack" and backpack_v2_pdf_path() is not None:
            return self._preview_backpack_pdf_template(
                job, logo, max_width=max_width, quality=quality
            )
        if family == "hat" and hats_pdf_path() is not None:
            return self._preview_hat_pdf_template(
                job, logo, max_width=max_width, quality=quality
            )
        # Poncho never falls through to the umbrella raster sheet.
        if family == "poncho":
            return self._preview_poncho_pdf_template(
                job, logo, max_width=max_width, quality=quality
            )
        if family == "sun_shirt":
            return self._preview_sun_shirt_pdf_template(
                job, logo, max_width=max_width, quality=quality
            )
        return self._preview_standard_canvas(
            job, logo, max_width=max_width, quality=quality
        )

    def _preview_standard_canvas(
        self,
        job: JobSpec,
        logo: PILImage.Image | None,
        *,
        max_width: int = 1400,
        quality: int = 88,
    ) -> list[tuple[str, bytes]]:
        previews: list[tuple[str, bytes]] = []
        for _page_no, title, page in self.iter_job_pages(job, logo):
            try:
                # PNG — JPEG mosquito on mid-tone fabrics (Blush) reads as white
                # spray around logo stamps. Soft LANCZOS downscale keeps alpha
                # blend; no binary restamp (that left speck islands).
                rgb = page.convert("RGB")
                if rgb.width > max_width:
                    ratio = max_width / rgb.width
                    rgb = rgb.resize(
                        (max_width, max(1, int(rgb.height * ratio))),
                        PILImage.Resampling.LANCZOS,
                    )
                buf = BytesIO()
                _ = quality
                rgb.save(buf, format="PNG", optimize=True)
                previews.append((title, buf.getvalue()))
            except Exception:
                print("Exporter Error:", traceback.format_exc(), flush=True)
        return previews

    def _preview_backpack_pdf_template(
        self,
        job: JobSpec,
        logo: PILImage.Image | None,
        *,
        max_width: int = 1400,
        quality: int = 88,
    ) -> list[tuple[str, bytes]]:
        """Rasterize the backpack PDF-template page for Streamlit preview."""
        import fitz

        try:
            pdf_bytes = self.render_backpack_with_pdf_template(job, logo)
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            page = doc[0]
            zoom = max(1.0, float(max_width) / float(page.rect.width))
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            img = PILImage.frombytes("RGB", (pix.width, pix.height), pix.samples)
            if img.width > max_width:
                ratio = max_width / img.width
                img = img.resize(
                    (max_width, max(1, int(img.height * ratio))),
                    PILImage.Resampling.LANCZOS,
                )
            buf = BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            title = self._page_title("backpack", 1)
            # Full Paula page: Front View + Artwork + Graphic Sample / dimensions.
            return [(title, buf.getvalue())]
        except Exception:
            print("Exporter Error:", traceback.format_exc(), flush=True)
            # Fall back to the raster Illustrator pipeline.
            return self._preview_standard_canvas(
                job, logo, max_width=max_width, quality=quality
            )

    def build_pdf(self, job: JobSpec, logo: PILImage.Image | None) -> bytes:
        family = self._job_family(job)
        if family == "backpack":
            return self.render_backpack_with_pdf_template(job, logo)
        if family == "hat":
            return self.render_hat_with_pdf_template(job, logo)
        if family == "poncho":
            return self.render_poncho_with_pdf_template(job, logo)
        if family == "sun_shirt":
            return self.render_sun_shirt_with_pdf_template(job, logo)
        return self.render_standard_canvas(job, logo)

    def _preview_hat_pdf_template(
        self,
        job: JobSpec,
        logo: PILImage.Image | None,
        *,
        max_width: int = 1400,
        quality: int = 88,
    ) -> list[tuple[str, bytes]]:
        """Rasterize the hat PDF-template page for Streamlit preview."""
        import fitz

        try:
            pdf_bytes = self.render_hat_with_pdf_template(job, logo)
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            page = doc[0]
            zoom = max(1.0, float(max_width) / float(page.rect.width))
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            img = PILImage.frombytes("RGB", (pix.width, pix.height), pix.samples)
            if img.width > max_width:
                ratio = max_width / img.width
                img = img.resize(
                    (max_width, max(1, int(img.height * ratio))),
                    PILImage.Resampling.LANCZOS,
                )
            buf = BytesIO()
            # PNG avoids JPEG mosquito noise that reads as white spray around logos.
            img.save(buf, format="PNG", optimize=True)
            title = self._page_title("hat", 1)
            return [(title, buf.getvalue())]
        except Exception:
            print("Exporter Error:", traceback.format_exc(), flush=True)
            return self._preview_standard_canvas(
                job, logo, max_width=max_width, quality=quality
            )

    def render_hat_with_pdf_template(
        self,
        job: JobSpec,
        logo: PILImage.Image | None,
    ) -> bytes:
        """Trek All-Weather Hat — Paula page + client logo on photo + GS.

        ``HAT_STATIC_PAGE_MAP`` supplies the Side/Front × Navy/Sage/Bone
        worksheet 1:1. When a logo is present, Paula's baked photo sample is
        healed away and restamped (2.4 cm foreshortened) plus the Graphic
        Sample box, both in Logo / graphic color.
        """
        import fitz

        pdf_path = hats_pdf_path()
        if pdf_path is None:
            return self.render_standard_canvas(job, logo)

        fill = hat_logo_fill_rgb(job.logo_color_name)
        mark = None
        if logo is not None:
            # Hard edges kill soft SVG AA that reads as white spray on navy photos.
            mark = self.renderer.prepare_logo(
                logo, job.resolved_knockout(), fill_rgb=fill, hard_edge=True
            )

        page_index = resolve_hat_page_index(job.panel_config, job.fabric_name)
        src = fitz.open(pdf_path)
        try:
            if page_index < 0 or page_index >= src.page_count:
                page_index = 0
            doc = fitz.open()
            doc.insert_pdf(src, from_page=page_index, to_page=page_index)
        finally:
            src.close()

        page = doc[0]
        spec = self._page_spec("hat", 1)
        # Clear Paula's empty navy project chip; stamp sidebar metadata + worksheet #3.
        self._pdf_clear_header_chip(page, spec)
        self._pdf_overlay_header(page, spec, job)
        self._pdf_overlay_worksheet_number(page, spec)
        # Always heal/wipe baked sample marks; stamp only when client logo exists.
        self._pdf_overlay_hat_logos(page, job, mark, page_index)
        # Sync Fabric Colors outer chip + Logo/Graphic Colors to sidebar picks.
        self._pdf_overlay_hat_fabric_swatch(page, job, page_index)
        self._pdf_overlay_hat_logo_swatch(page, job, page_index)

        place = resolve_hat_placement(job.panel_config)
        meta = doc.metadata or {}
        meta.update(
            {
                "title": worksheet_filename(job.client, job.year, "hat").replace(".pdf", ""),
                "author": "Weatherman Virtual Mockup Creator",
                "subject": "PRODUCTION WORKSHEET",
                "keywords": (
                    f"style=40001;"
                    f"placement={place.get('label') or job.panel_config};"
                    f"fabric={job.fabric_name};"
                    f"logo={job.logo_color_name};"
                    f"paula_page={page_index + 1}"
                ),
            }
        )
        doc.set_metadata(meta)
        out = doc.tobytes(deflate=True, garbage=3)
        doc.close()
        return out

    def _pdf_overlay_hat_logos(
        self,
        page,
        job: JobSpec,
        mark: PILImage.Image | None,
        page_index: int,
    ) -> None:
        """Heal baked photo sample, then stamp client logo on photo + Graphic Sample.

        When ``mark`` is None, slots stay as clean fabric placeholders (no Proper).
        Photo stamp uses ``HAT_PHOTO_OVERLAYS`` (Side/Front × fabric) at the
        foreshortened 2.4 cm placement between vents. GS gets a solid fabric plate.
        """
        slots = hat_overlay_slots(page_index)
        fabric = job.fabric_rgb

        photo = slots.get("photo") or {}
        photo_box = photo.get("box")
        if photo_box:
            cover = photo.get("cover") or photo_box
            # Heal Paula's baked Mubadala, then stamp the prepared (white/black) mark.
            if not self._pdf_heal_hat_photo_bitmap(page, cover):
                self._pdf_inpaint_baked_hat_mark(page, cover)
            self._pdf_insert_mark(
                page,
                photo_box,
                mark,
                rotate=float(photo.get("rotate") or 0.0),
                fit_pad=float(photo.get("fit_pad") or 0.04),
                crisp=True,
                crisp_threshold=160,
            )

        gs = slots.get("gs") or {}
        gs_box = gs.get("box")
        if gs_box:
            cover = gs.get("cover") or gs_box
            # Wipe Paula's OUTER plate (+ nested navy/white insets) to one fabric
            # block — cover must include the outer ring or Sage shows dual squares.
            cx, cy, cw, ch = cover
            pad = 2.0
            wiped = (cx - pad, cy - pad, cw + 2 * pad, ch + 2 * pad)
            self._pdf_redact_fill(page, wiped, fabric, remove_line_art=True)
            self._pdf_insert_mark(
                page,
                gs_box,
                mark,
                rotate=float(gs.get("rotate") or 0.0),
                fit_pad=0.10,
                crisp=True,
                crisp_threshold=128,
            )

    def _pdf_overlay_hat_fabric_swatch(
        self,
        page,
        job: JobSpec,
        page_index: int,
    ) -> None:
        """Paint the Fabric Colors outer chip with the active catalog fabric RGB."""
        layout = hat_fabric_swatch_layout(page_index)
        swatch = layout.get("swatch")
        if not swatch:
            return
        self._pdf_fill_rect(page, swatch, job.fabric_rgb)

    def _pdf_overlay_hat_logo_swatch(
        self,
        page,
        job: JobSpec,
        page_index: int,
    ) -> None:
        """Replace Paula's three Logo/Graphic chips with the active print color only."""
        layout = hat_logo_swatch_layout(page_index)
        wipe = layout.get("wipe")
        swatch = layout.get("swatch")
        label_box = layout.get("label")
        if not wipe or not swatch or not label_box:
            return

        fill = hat_logo_fill_rgb(job.logo_color_name)
        logo_rgb = (128, 128, 128) if fill is None else fill

        # Redact Paula's three hardcoded rows (drawings + text), then stamp one chip.
        self._pdf_redact_fill(page, wipe, (255, 255, 255))
        if is_full_color_logo(job.logo_color_name):
            self._pdf_draw_cmyk_swatch(page, swatch)
        else:
            self._pdf_fill_rect(page, swatch, logo_rgb)
            if max(logo_rgb) > 210:
                page.draw_rect(
                    self._pdf_rect(swatch),
                    color=self._pdf_rgb((35, 35, 35)),
                    fill=None,
                    width=1.0,
                )
        x, y, _w, h = label_box
        page.insert_text(
            (x, y + h * 0.72),
            logo_sheet_label(job.logo_color_name),
            fontsize=float(layout.get("font_pt") or 32),
            fontname="hebo",
            color=self._pdf_rgb(NAVY),
        )

    def _pdf_redact_fill(
        self,
        page,
        box: tuple[float, float, float, float],
        rgb: tuple[int, int, int],
        *,
        remove_line_art: bool = False,
    ) -> None:
        """Hard-remove page content inside ``box`` and fill with ``rgb``.

        When ``remove_line_art`` is True, also drop overlapping vector drawings
        (needed for sun shirt Artwork plates where Paula's Mubadala is line art
        that extends past the visible card edge).
        """
        import fitz

        page.add_redact_annot(self._pdf_rect(box), fill=self._pdf_rgb(rgb))
        if remove_line_art:
            page.apply_redactions(
                images=fitz.PDF_REDACT_IMAGE_PIXELS,
                graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED,
                text=fitz.PDF_REDACT_TEXT_REMOVE,
            )
        else:
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)

    def _pdf_heal_hat_photo_bitmap(
        self,
        page,
        box: tuple[float, float, float, float],
    ) -> bool:
        """Inpaint Paula's baked mark inside the embedded photo XObject.

        Edits pixels in-place so no circular/rectangular overlay is stamped on
        top of the hat. Returns False if no overlapping photo image is found.
        """
        import cv2
        import fitz
        import numpy as np

        cover = self._pdf_rect(box)
        if cover.width < 2 or cover.height < 2:
            return False
        doc = page.parent
        target = None
        img_rect = None
        for info in page.get_images(full=True):
            xref = int(info[0])
            for r in page.get_image_rects(xref):
                if r.intersects(cover) and r.width > 200 and r.height > 100:
                    if target is None or r.width * r.height > img_rect.width * img_rect.height:
                        target = xref
                        img_rect = r
        if target is None or img_rect is None:
            return False

        meta = doc.extract_image(target)
        pil = PILImage.open(BytesIO(meta["image"])).convert("RGB")
        arr = np.array(pil)
        ih, iw = arr.shape[:2]
        # Map PDF cover → image pixel crop (image may be letterboxed in img_rect).
        sx = iw / float(img_rect.width)
        sy = ih / float(img_rect.height)
        x0 = int(max(0, (cover.x0 - img_rect.x0) * sx))
        y0 = int(max(0, (cover.y0 - img_rect.y0) * sy))
        x1 = int(min(iw, (cover.x1 - img_rect.x0) * sx))
        y1 = int(min(ih, (cover.y1 - img_rect.y0) * sy))
        if x1 - x0 < 4 or y1 - y0 < 4:
            return False

        crop = arr[y0:y1, x0:x1].copy()
        hh, ww = crop.shape[:2]
        r = crop[:, :, 0].astype(np.int16)
        g = crop[:, :, 1].astype(np.int16)
        b = crop[:, :, 2].astype(np.int16)
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        band = max(2, min(hh, ww) // 8)
        rim = np.zeros((hh, ww), dtype=bool)
        rim[:band, :] = True
        rim[-band:, :] = True
        rim[:, :band] = True
        rim[:, -band:] = True
        if not rim.any():
            return False
        med = np.median(crop[rim].astype(np.float32), axis=0)
        med_lum = float(0.2126 * med[0] + 0.7152 * med[1] + 0.0722 * med[2])
        # Paula sample = red ring + white glyphs + navy disc darker than local fabric.
        # Absolute navy (lum<95) matches Navy hat weave and wiped the whole crown.
        chroma = crop.max(axis=2) - crop.min(axis=2)
        red = (r > 100) & (g < 140) & (b < 140) & (r > g + 15) & (r > b + 15)
        white = (lum >= 190) & (chroma < 45)
        navy = (lum < med_lum - 18.0) & (b > r + 8) & (b >= g - 5)
        seed = (red | white | navy).astype(np.uint8) * 255
        if not seed.any():
            return False
        seed = cv2.dilate(
            seed, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=2
        )
        cnts, _ = cv2.findContours(seed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            return False
        (cx, cy), radius = cv2.minEnclosingCircle(max(cnts, key=cv2.contourArea))
        # Pad past the red ring so pink / white bevel crumbs cannot remain.
        radius = float(radius) + max(4.0, min(hh, ww) * 0.12)
        disc = np.zeros((hh, ww), dtype=np.uint8)
        cv2.circle(
            disc, (int(round(cx)), int(round(cy))), int(round(radius)), 255, -1
        )
        disc[:band, :] = 0
        disc[-band:, :] = 0
        disc[:, :band] = 0
        disc[:, -band:] = 0
        # Drop only page-background white that touches the crop border. Interior
        # bright pixels are badge glyphs and must stay inside the wipe — an
        # earlier lum<125 gate skipped them and left a white Proper crest.
        bright = ((lum > 220) & (chroma < 30)).astype(np.uint8) * 255
        if bright.any():
            n_lab, labels, stats, _ = cv2.connectedComponentsWithStats(
                bright, connectivity=8
            )
            for li in range(1, n_lab):
                x = int(stats[li, cv2.CC_STAT_LEFT])
                y = int(stats[li, cv2.CC_STAT_TOP])
                bw = int(stats[li, cv2.CC_STAT_WIDTH])
                bh = int(stats[li, cv2.CC_STAT_HEIGHT])
                touches = x <= 0 or y <= 0 or x + bw >= ww or y + bh >= hh
                if touches:
                    disc[labels == li] = 0
        if not disc.any():
            return False
        # Fabric sample outside the wipe for the solid crown fill.
        fabricish = (lum < 140.0) & (chroma < 55)
        outer = cv2.dilate(disc, np.ones((9, 9), np.uint8), iterations=2)
        ring = (outer > 0) & (disc == 0) & fabricish
        if int(ring.sum()) < 24:
            ring = rim & (disc == 0) & fabricish
        ring_px = crop[ring]
        if len(ring_px) < 8:
            return False
        local = np.median(ring_px.astype(np.float32), axis=0)
        # Telea clones neighboring weave so the wipe matches crown shading (no
        # hard rectangular plate). Per-channel Gaussian noise was the rainbow
        # halo under Navy Side View stamps.
        mask = cv2.dilate(disc, np.ones((3, 3), np.uint8), iterations=1)
        healed_rgb = cv2.inpaint(crop, mask, 5, cv2.INPAINT_TELEA)
        hr, hg, hb = (
            healed_rgb[:, :, 0].astype(np.int16),
            healed_rgb[:, :, 1].astype(np.int16),
            healed_rgb[:, :, 2].astype(np.int16),
        )
        hlum = 0.2126 * hr + 0.7152 * hg + 0.0722 * hb
        hchroma = healed_rgb.max(axis=2) - healed_rgb.min(axis=2)
        crumb = (
            ((hr > 100) & (hg < 140) & (hb < 140) & (hr > hg + 12) & (hr > hb + 12))
            | ((hlum >= 185.0) & (hchroma < 45) & (disc > 0))
            | ((hlum >= med_lum + 35.0) & (hchroma < 45) & (disc > 0))
        )
        if crumb.any():
            healed_rgb[crumb] = np.clip(local, 0, 255).astype(np.uint8)
        arr[y0:y1, x0:x1] = healed_rgb
        out = PILImage.fromarray(arr, "RGB")
        buf = BytesIO()
        out.save(buf, format="PNG", optimize=True)
        try:
            page.replace_image(target, stream=buf.getvalue())
        except Exception:
            doc.update_stream(target, buf.getvalue())
        return True

    def _pdf_inpaint_baked_hat_mark(
        self,
        page,
        box: tuple[float, float, float, float],
    ) -> None:
        """Fallback: clear baked sample with a local-fabric circular overlay."""
        import cv2
        import fitz
        import numpy as np

        rect = self._pdf_rect(box)
        if rect.width < 2 or rect.height < 2:
            return
        zoom = 4.0
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=rect, alpha=False)
        rgb = (
            np.frombuffer(pix.samples, dtype=np.uint8)
            .reshape(pix.height, pix.width, 3)
            .copy()
        )
        hh, ww = int(rgb.shape[0]), int(rgb.shape[1])
        r = rgb[:, :, 0].astype(np.int16)
        g = rgb[:, :, 1].astype(np.int16)
        b = rgb[:, :, 2].astype(np.int16)
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        on_hat = (lum < 150) & (rgb.mean(axis=2) < 160)
        band = max(3, min(hh, ww) // 10)
        rim = np.zeros((hh, ww), dtype=bool)
        rim[:band, :] = True
        rim[-band:, :] = True
        rim[:, :band] = True
        rim[:, -band:] = True
        rim &= on_hat
        if not rim.any():
            return
        med = np.median(rgb[rim].astype(np.float32), axis=0)
        red = (r > 130) & (g < 125) & (b < 125) & (r > g + 25) & (r > b + 25)
        bright = lum >= 155
        delta = np.linalg.norm(rgb.astype(np.float32) - med, axis=2) > 18.0
        ink = ((red | bright | delta) & on_hat).astype(np.uint8) * 255
        if not ink.any():
            return
        ink = cv2.dilate(
            ink, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)), iterations=1
        )
        cnts, _ = cv2.findContours(ink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            return
        pts = max(cnts, key=cv2.contourArea)
        (cx, cy), radius = cv2.minEnclosingCircle(pts)
        radius = float(radius) + max(6.0, min(hh, ww) * 0.06)
        mark_mask = np.zeros((hh, ww), dtype=np.uint8)
        cv2.circle(mark_mask, (int(round(cx)), int(round(cy))), int(round(radius)), 255, -1)
        mark_mask = cv2.bitwise_and(mark_mask, on_hat.astype(np.uint8) * 255)
        if not mark_mask.any():
            return
        yy, xx = np.ogrid[:hh, :ww]
        dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
        core_r = max(1.0, radius * 0.95)
        alpha = np.clip((radius - dist) / max(1.0, radius - core_r), 0.0, 1.0)
        alpha = np.where(dist <= core_r, 1.0, alpha)
        alpha = np.where(mark_mask > 0, alpha, 0.0)
        rgba = np.zeros((hh, ww, 4), dtype=np.uint8)
        rgba[:, :, 0] = int(med[0])
        rgba[:, :, 1] = int(med[1])
        rgba[:, :, 2] = int(med[2])
        rgba[:, :, 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
        out = PILImage.fromarray(rgba, "RGBA")
        page.insert_image(
            rect,
            stream=self._pdf_png_bytes(out),
            keep_proportion=False,
            overlay=True,
        )

    def _preview_poncho_pdf_template(
        self,
        job: JobSpec,
        logo: PILImage.Image | None,
        *,
        max_width: int = 1400,
        quality: int = 88,
    ) -> list[tuple[str, bytes]]:
        """Rasterize the poncho PDF-template page for Streamlit preview.

        Never falls back to the umbrella raster sheet — that mis-routed Cloud
        previews when ``Ponchos-Mockups.pdf`` was missing from the checkout.
        """
        import fitz

        pdf_bytes = self.render_poncho_with_pdf_template(job, logo)
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        try:
            page = doc[0]
            zoom = max(1.0, float(max_width) / float(page.rect.width))
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            img = PILImage.frombytes("RGB", (pix.width, pix.height), pix.samples)
            if img.width > max_width:
                ratio = max_width / img.width
                img = img.resize(
                    (max_width, max(1, int(img.height * ratio))),
                    PILImage.Resampling.LANCZOS,
                )
            buf = BytesIO()
            # PNG avoids JPEG mosquito noise that reads as white spray around logos.
            img.save(buf, format="PNG", optimize=True)
            title = self._page_title("poncho", 1)
            return [(title, buf.getvalue())]
        finally:
            doc.close()

    def render_poncho_with_pdf_template(
        self,
        job: JobSpec,
        logo: PILImage.Image | None,
    ) -> bytes:
        """Stride Pullover Poncho — Paula page + client logo on mockup + GS.

        ``PONCHO_STATIC_PAGE_MAP`` supplies the Front/Back × Navy/Sage/Bone/Chocolate
        worksheet 1:1. When a logo is present, it replaces Paula's baked sample
        on the photo mockup, Artwork plate, and Graphic Sample box (7 cm),
        recolored by Logo / graphic color. Umbrella/backpack/hat paths untouched.
        """
        import fitz

        pdf_path = ponchos_pdf_path()
        if pdf_path is None:
            raise FileNotFoundError(
                "Ponchos-Mockups.pdf not found. Place it at the repo root "
                "(or assets/templates/official/poncho/) so Stride Pullover "
                "Poncho proofs can load Paula's static pages."
            )

        fill = poncho_logo_fill_rgb(job.logo_color_name)
        mark = None
        if logo is not None:
            mark = self.renderer.prepare_logo(
                logo, job.resolved_knockout(), fill_rgb=fill, hard_edge=True
            )

        page_index = resolve_poncho_page_index(job.panel_config, job.fabric_name)
        src = fitz.open(pdf_path)
        try:
            if page_index < 0 or page_index >= src.page_count:
                page_index = 0
            doc = fitz.open()
            doc.insert_pdf(src, from_page=page_index, to_page=page_index)
        finally:
            src.close()

        page = doc[0]
        spec = self._page_spec("poncho", 1)
        self._pdf_clear_header_chip(page, spec)
        self._pdf_overlay_header(page, spec, job)
        self._pdf_overlay_worksheet_number(page, spec)
        # Heal/wipe baked samples even with no upload; stamp only when mark exists.
        self._pdf_overlay_poncho_logos(page, job, mark, page_index)
        self._pdf_overlay_poncho_logo_swatch(page, job, page_index)

        place = resolve_poncho_placement(job.panel_config)
        meta = doc.metadata or {}
        meta.update(
            {
                "title": worksheet_filename(job.client, job.year, "poncho").replace(".pdf", ""),
                "author": "Weatherman Virtual Mockup Creator",
                "subject": "PRODUCTION WORKSHEET",
                "keywords": (
                    f"style=23001;"
                    f"placement={place.get('label') or job.panel_config};"
                    f"fabric={job.fabric_name};"
                    f"logo={job.logo_color_name};"
                    f"paula_page={page_index + 1}"
                ),
            }
        )
        doc.set_metadata(meta)
        out = BytesIO()
        doc.save(out, garbage=3, deflate=True)
        doc.close()
        return out.getvalue()

    def _pdf_overlay_poncho_logos(
        self,
        page,
        job: JobSpec,
        mark: PILImage.Image | None,
        page_index: int,
    ) -> None:
        """Stamp prepared client logo onto poncho photo + Artwork + GS (+ Front draw).

        When ``mark`` is None, baked samples are wiped to clean fabric placeholders.
        Photo path: Paula's chest/back samples are vector drawings on top of the
        photo (not baked pixels), so clear with a photo-fabric clone then stamp.
        Artwork: wipe the FULL fabric card so nested navy rings cannot remain.
        Front GS: solid plate wipe. Front draw / Back body sample: local
        fabric-circle wipe so no catalog-color rect frames the logo.
        """
        slots = poncho_overlay_slots(page_index)
        fabric = job.fabric_rgb

        photo = slots.get("photo") or {}
        photo_box = photo.get("box")
        if photo_box:
            cover = photo.get("cover") or photo_box
            # Clone pristine photo weave over the vector sample (do not redact the
            # XObject first — that would flatten the patch to solid fabric).
            self._pdf_cover_poncho_photo_mark(page, cover)
            self._pdf_insert_mark(
                page,
                photo_box,
                mark,
                rotate=float(photo.get("rotate") or 0.0),
                fit_pad=float(photo.get("fit_pad") or 0.02),
                crisp=True,
                crisp_threshold=160,
            )

        for key in ("artwork", "gs", "draw"):
            slot = slots.get(key) or {}
            box = slot.get("box")
            if not box:
                continue
            cover = slot.get("cover") or box
            if key == "draw" or slot.get("wipe") == "fabric_circle":
                # Circular fabric wipe — no white/rect backing under tech-pack logo.
                self._pdf_cover_poncho_draw_mark(page, cover, fabric)
            else:
                wipe_rgb = slot.get("wipe_rgb") or fabric
                cx, cy, cw, ch = cover
                pad = 4.0 if key == "artwork" else 2.0
                wiped = (cx - pad, cy - pad, cw + 2 * pad, ch + 2 * pad)
                self._pdf_redact_fill(page, wiped, tuple(int(v) for v in wipe_rgb))
            self._pdf_insert_mark(
                page,
                box,
                mark,
                rotate=float(slot.get("rotate") or 0.0),
                fit_pad=float(slot.get("fit_pad") or 0.10),
                crisp=True,
                crisp_threshold=128,
            )

    def _pdf_overlay_poncho_logo_swatch(
        self,
        page,
        job: JobSpec,
        page_index: int,
    ) -> None:
        """Replace Paula's three Logo/Graphic chips with the active print color only."""
        layout = poncho_logo_swatch_layout(page_index)
        wipe = layout.get("wipe")
        swatch = layout.get("swatch")
        label_box = layout.get("label")
        if not wipe or not swatch or not label_box:
            return

        fill = poncho_logo_fill_rgb(job.logo_color_name)
        logo_rgb = (128, 128, 128) if fill is None else fill

        self._pdf_redact_fill(page, wipe, (255, 255, 255))
        if is_full_color_logo(job.logo_color_name):
            self._pdf_draw_cmyk_swatch(page, swatch)
        else:
            self._pdf_fill_rect(page, swatch, logo_rgb)
            if max(logo_rgb) > 210:
                page.draw_rect(
                    self._pdf_rect(swatch),
                    color=self._pdf_rgb((35, 35, 35)),
                    fill=None,
                    width=1.0,
                )
        x, y, _w, h = label_box
        page.insert_text(
            (x, y + h * 0.72),
            logo_sheet_label(job.logo_color_name),
            fontsize=float(layout.get("font_pt") or 32),
            fontname="hebo",
            color=self._pdf_rgb(NAVY),
        )

    def _pdf_cover_poncho_draw_mark(
        self,
        page,
        box: tuple[float, float, float, float],
        fabric_rgb: tuple[int, int, int],
    ) -> None:
        """Clear tech-pack / back-body sample into local line-drawing fill.

        Catalog fabric RGB often mismatches Paula's flat body, so a rectangular
        wipe reads as a darker container box. Sample body color from a ring
        outside the baked mark, redact, then stamp a hard circle of that fill
        so no square edge remains under the transparent client logo.
        """
        import fitz
        import numpy as np

        rect = self._pdf_rect(box)
        if rect.width < 2 or rect.height < 2:
            return
        # Expand sample clip so the rim sits on clean body, not on the mark ring.
        pad_pt = max(12.0, min(rect.width, rect.height) * 0.18)
        sample = fitz.Rect(
            rect.x0 - pad_pt,
            rect.y0 - pad_pt,
            rect.x1 + pad_pt,
            rect.y1 + pad_pt,
        )
        zoom = 3.0
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=sample, alpha=False)
        rgb = (
            np.frombuffer(pix.samples, dtype=np.uint8)
            .reshape(pix.height, pix.width, 3)
            .copy()
        )
        hh, ww = int(rgb.shape[0]), int(rgb.shape[1])
        r = rgb[:, :, 0].astype(np.int16)
        g = rgb[:, :, 1].astype(np.int16)
        b = rgb[:, :, 2].astype(np.int16)
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        # Outer band of the expanded clip = poncho body; exclude mark ink.
        band = max(3, int(pad_pt * zoom * 0.85))
        rim = np.zeros((hh, ww), dtype=bool)
        rim[:band, :] = True
        rim[-band:, :] = True
        rim[:, :band] = True
        rim[:, -band:] = True
        red = (r > 120) & (g < 130) & (b < 130) & (r > g + 15)
        bright = lum >= 200
        # Also skip near-white plate rings baked into the sample.
        fabric_rim = rim & ~red & ~bright & (lum < 190)
        if fabric_rim.any():
            med = np.median(rgb[fabric_rim].astype(np.float32), axis=0)
            fill = (int(med[0]), int(med[1]), int(med[2]))
        else:
            fill = tuple(int(v) for v in fabric_rgb)

        # Redact into sampled body color only — a hard circle overlay left a
        # 1px ring, and catalog RGB left a visible square. Matched fill blends.
        self._pdf_redact_fill(page, box, fill)

    def _pdf_cover_poncho_photo_mark(
        self,
        page,
        box: tuple[float, float, float, float],
    ) -> None:
        """Hide Paula's vector chest/back sample with a cloned photo-fabric patch.

        Poncho marks sit as drawings above the photo XObject (not in bitmap
        pixels). Overlay the clean photo crop over the cover box so weave and
        lighting match exactly — no flat disc and no circular guide ring.
        """
        import fitz

        rect = self._pdf_rect(box)
        if rect.width < 2 or rect.height < 2:
            return
        doc = page.parent
        target = None
        img_rect = None
        for info in page.get_images(full=True):
            xref = int(info[0])
            for r in page.get_image_rects(xref):
                if r.intersects(rect) and r.width > 200 and r.height > 100:
                    if target is None or r.width * r.height > img_rect.width * img_rect.height:
                        target = xref
                        img_rect = r
        if target is None or img_rect is None:
            return

        import numpy as np

        meta = doc.extract_image(target)
        pil = PILImage.open(BytesIO(meta["image"])).convert("RGB")
        arr = np.array(pil)
        ih, iw = arr.shape[:2]
        sx = iw / float(img_rect.width)
        sy = ih / float(img_rect.height)
        x0 = int(max(0, (rect.x0 - img_rect.x0) * sx))
        y0 = int(max(0, (rect.y0 - img_rect.y0) * sy))
        x1 = int(min(iw, (rect.x1 - img_rect.x0) * sx))
        y1 = int(min(ih, (rect.y1 - img_rect.y0) * sy))
        if x1 - x0 < 4 or y1 - y0 < 4:
            return
        photo_crop = PILImage.fromarray(arr[y0:y1, x0:x1], "RGB")
        # Opaque photo clone — hides vector sample without a circular disc edge.
        page.insert_image(
            rect,
            stream=self._pdf_png_bytes(photo_crop),
            keep_proportion=False,
            overlay=True,
        )

    def _preview_sun_shirt_pdf_template(
        self,
        job: JobSpec,
        logo: PILImage.Image | None,
        *,
        max_width: int = 1400,
        quality: int = 88,
    ) -> list[tuple[str, bytes]]:
        """Rasterize sun shirt PDF-template page(s) for Streamlit preview."""
        import fitz

        try:
            pdf_bytes = self.render_sun_shirt_with_pdf_template(job, logo)
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            out: list[tuple[str, bytes]] = []
            keys = [k for k in job.product_keys if style_family(k) == "sun_shirt"]
            for i, page in enumerate(doc):
                zoom = max(1.0, float(max_width) / float(page.rect.width))
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                img = PILImage.frombytes("RGB", (pix.width, pix.height), pix.samples)
                if img.width > max_width:
                    ratio = max_width / img.width
                    img = img.resize(
                        (max_width, max(1, int(img.height * ratio))),
                        PILImage.Resampling.LANCZOS,
                    )
                buf = BytesIO()
                img.save(buf, format="PNG", optimize=True)
                key = keys[i] if i < len(keys) else "upf_hooded_sun_shirt"
                out.append((self._sun_shirt_page_title(key), buf.getvalue()))
            doc.close()
            return out
        except Exception:
            print("Exporter Error:", traceback.format_exc(), flush=True)
            return []

    def render_sun_shirt_with_pdf_template(
        self,
        job: JobSpec,
        logo: PILImage.Image | None,
    ) -> bytes:
        """Sun Shirts — Paula page(s) + client logo on mockup + Artwork + GS + draw.

        ``SUN_SHIRT_STATIC_PAGE_MAP`` supplies the Product × Fabric worksheet 1:1.
        When a logo is present, it replaces Paula's baked sample on the photo
        mockup, Artwork plate, Graphic Sample (41 mm), and tech-pack draw,
        recolored by Logo / graphic color. Other product families untouched.
        """
        import fitz

        pdf_path = sun_shirts_pdf_path()
        if pdf_path is None:
            raise FileNotFoundError(
                "Sun-Shirts-Mockups.pdf not found. Place it at the repo root "
                "(or assets/templates/official/sun_shirt/) so Sun Shirt proofs "
                "can load Paula's static pages."
            )

        fill = sun_shirt_logo_fill_rgb(job.logo_color_name)
        mark = None
        if logo is not None:
            mark = self.renderer.prepare_logo(
                logo, job.resolved_knockout(), fill_rgb=fill, hard_edge=True
            )

        product_keys = [k for k in job.product_keys if style_family(k) == "sun_shirt"]
        if not product_keys:
            product_keys = ["upf_hooded_sun_shirt"]
        # Only emit worksheets whose Paula map includes the active fabric colorway.
        matched = [
            k for k in product_keys if sun_shirt_supports_fabric(k, job.fabric_name)
        ]
        product_keys = matched or product_keys[:1]

        src = fitz.open(pdf_path)
        doc = fitz.open()
        try:
            for product_key in product_keys:
                page_index = resolve_sun_shirt_page_index(product_key, job.fabric_name)
                if page_index < 0 or page_index >= src.page_count:
                    page_index = 0 if product_key == "upf_hooded_sun_shirt" else 4
                doc.insert_pdf(src, from_page=page_index, to_page=page_index)
                page = doc[-1]
                spec = self._page_spec("sun_shirt", 1)
                self._pdf_clear_header_chip(page, spec)
                self._pdf_overlay_header(page, spec, job)
                self._pdf_overlay_worksheet_number(page, spec)
                # Heal/wipe baked samples even with no upload; stamp only when mark exists.
                self._pdf_overlay_sun_shirt_logos(page, job, mark, page_index)
                self._pdf_overlay_sun_shirt_fabric_swatch(page, job, page_index)
                self._pdf_overlay_sun_shirt_logo_swatch(page, job, page_index)
        finally:
            src.close()

        place = resolve_sun_shirt_placement(job.panel_config, product_keys[0])
        style_nums = []
        for key in product_keys:
            sn = (product_specs().get(key) or {}).get("style_number")
            if sn:
                style_nums.append(str(sn))
        meta = doc.metadata or {}
        meta.update(
            {
                "title": worksheet_filename(job.client, job.year, "sun_shirt").replace(
                    ".pdf", ""
                ),
                "author": "Weatherman Virtual Mockup Creator",
                "subject": "PRODUCTION WORKSHEET",
                "keywords": (
                    f"style={'+'.join(style_nums) or 'HS01'};"
                    f"placement={place.get('label') or job.panel_config};"
                    f"fabric={job.fabric_name};"
                    f"logo={job.logo_color_name}"
                ),
            }
        )
        doc.set_metadata(meta)
        out = BytesIO()
        doc.save(out, garbage=3, deflate=True)
        doc.close()
        return out.getvalue()

    def _pdf_overlay_sun_shirt_logos(
        self,
        page,
        job: JobSpec,
        mark: PILImage.Image | None,
        page_index: int,
    ) -> None:
        """Stamp prepared client logo onto sun shirt photo + Artwork + GS + draw.

        When ``mark`` is None, baked samples are wiped to clean fabric placeholders.
        Photo path: heal baked sample inside the embedded photo bitmap (no disc).
        Artwork / GS: solid wipe then stamp. Draw: local fabric-circle wipe.
        """
        slots = sun_shirt_overlay_slots(page_index)
        fabric = job.fabric_rgb

        photo = slots.get("photo") or {}
        photo_box = photo.get("box")
        if photo_box:
            cover = photo.get("cover") or photo_box
            # Baked into photo XObject — heal logo ink only (not bright white fabric).
            if not self._pdf_heal_sun_shirt_photo_bitmap(page, cover, fabric):
                self._pdf_inpaint_baked_hat_mark(page, cover)
            self._pdf_insert_mark(
                page,
                photo_box,
                mark,
                rotate=float(photo.get("rotate") or 0.0),
                fit_pad=float(photo.get("fit_pad") or 0.02),
                crisp=True,
                crisp_threshold=160,
            )

        # One Artwork-plate sample shared with GS so the 41 mm callout matches.
        artwork_slot = slots.get("artwork") or {}
        artwork_cover = artwork_slot.get("cover") or artwork_slot.get("box")
        artwork_fabric = (
            self._pdf_sample_sun_shirt_artwork_fabric(page, artwork_cover, fabric)
            if artwork_cover
            else tuple(int(v) for v in fabric)
        )

        for key in ("artwork", "gs", "draw"):
            slot = slots.get(key) or {}
            box = slot.get("box")
            if not box:
                continue
            cover = slot.get("cover") or box
            if key == "draw" or slot.get("wipe") == "fabric_circle":
                # Local body sample (Paula fill ≠ catalog NRF) + strip vectors so
                # no white/catalog-color square frames the chest stamp.
                self._pdf_wipe_sun_shirt_draw_mark(page, cover, fabric)
            elif key == "artwork" or slot.get("wipe") == "match_artwork":
                # Artwork + GS: same Paula plate RGB (not darker catalog NRF).
                wipe_rgb = artwork_fabric
                cx, cy, cw, ch = cover
                pad = 4.0 if key == "artwork" else 2.0
                wiped = (cx - pad, cy - pad, cw + 2 * pad, ch + 2 * pad)
                self._pdf_redact_fill(
                    page,
                    wiped,
                    wipe_rgb,
                    remove_line_art=(key == "artwork"),
                )
                self._pdf_fill_rect(page, wiped, wipe_rgb)
            else:
                wipe_rgb = slot.get("wipe_rgb") or fabric
                cx, cy, cw, ch = cover
                pad = 2.0
                wiped = (cx - pad, cy - pad, cw + 2 * pad, ch + 2 * pad)
                self._pdf_redact_fill(page, wiped, tuple(int(v) for v in wipe_rgb))
            self._pdf_insert_mark(
                page,
                box,
                mark,
                rotate=float(slot.get("rotate") or 0.0),
                fit_pad=float(slot.get("fit_pad") or 0.10),
                crisp=True,
                crisp_threshold=128,
            )

    def _pdf_heal_sun_shirt_photo_bitmap(
        self,
        page,
        box: tuple[float, float, float, float],
        fabric_rgb: tuple[int, int, int],
    ) -> bool:
        """Clear Paula's baked chest mark inside the photo XObject.

        Branch on the *photo rim* luminance (not catalog NRF): Iron Sage NRF is
        darker than the photographed weave, so catalog lum wrongly took the dark
        path, treated fabric as bright ink, and left a TELEA ghost under the
        client stamp. Fill the enclosing disc with local fabric + weave noise
        (same approach as hat photo heal) so only the stamped logo remains.
        """
        import cv2
        import numpy as np

        cover = self._pdf_rect(box)
        if cover.width < 2 or cover.height < 2:
            return False
        doc = page.parent
        target = None
        img_rect = None
        for info in page.get_images(full=True):
            xref = int(info[0])
            for r in page.get_image_rects(xref):
                if r.intersects(cover) and r.width > 200 and r.height > 100:
                    if target is None or r.width * r.height > img_rect.width * img_rect.height:
                        target = xref
                        img_rect = r
        if target is None or img_rect is None:
            return False

        meta = doc.extract_image(target)
        pil = PILImage.open(BytesIO(meta["image"])).convert("RGB")
        arr = np.array(pil)
        ih, iw = arr.shape[:2]
        sx = iw / float(img_rect.width)
        sy = ih / float(img_rect.height)
        x0 = int(max(0, (cover.x0 - img_rect.x0) * sx))
        y0 = int(max(0, (cover.y0 - img_rect.y0) * sy))
        x1 = int(min(iw, (cover.x1 - img_rect.x0) * sx))
        y1 = int(min(ih, (cover.y1 - img_rect.y0) * sy))
        if x1 - x0 < 4 or y1 - y0 < 4:
            return False

        crop = arr[y0:y1, x0:x1].copy()
        hh, ww = crop.shape[:2]
        r = crop[:, :, 0].astype(np.int16)
        g = crop[:, :, 1].astype(np.int16)
        b = crop[:, :, 2].astype(np.int16)
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        band = max(2, min(hh, ww) // 8)
        rim = np.zeros((hh, ww), dtype=bool)
        rim[:band, :] = True
        rim[-band:, :] = True
        rim[:, :band] = True
        rim[:, -band:] = True
        if not rim.any():
            return False
        med = np.median(crop[rim].astype(np.float32), axis=0)
        med_lum = float(0.2126 * med[0] + 0.7152 * med[1] + 0.0722 * med[2])
        _ = fabric_rgb  # API compat; branch uses photographed rim, not NRF.
        # Mubadala sample: red ring + navy disc (+ white glyphs on dark shirts).
        red = (r > 120) & (g < 130) & (b < 130) & (r > g + 15) & (r > b + 15)
        # Absolute navy matches Navy-shirt weave — only use on light/mid fabric.
        navy_abs = (b > g + 10) & (b > r + 10) & (b < 160) & (lum < 140) & (lum > 20)
        navy_rel = (lum < med_lum - 18.0) & (b > r + 8) & (b >= g - 5)
        if med_lum >= 160.0:
            # Light / mid shirts (White, Iron Sage, …) — never treat weave as ink.
            ink = ((red | navy_abs | navy_rel).astype(np.uint8) * 255)
        else:
            bright = (lum >= 170) & (
                np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b) < 40
            )
            # Dark shirts: red ring + white glyphs + darker-than-rim navy only.
            ink = ((red | bright | navy_rel).astype(np.uint8) * 255)
        if not ink.any():
            delta = np.linalg.norm(crop.astype(np.float32) - med, axis=2) > 35.0
            if med_lum >= 160.0:
                ink = (delta & (lum < 200)).astype(np.uint8) * 255
            else:
                ink = delta.astype(np.uint8) * 255
        if not ink.any():
            return False
        ink = cv2.dilate(
            ink, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=2
        )
        cnts, _ = cv2.findContours(ink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            return False
        (cx, cy), radius = cv2.minEnclosingCircle(max(cnts, key=cv2.contourArea))
        # Pad past the red ring; do not carve a rim band out of the disc — Iron
        # Sage covers sit tight and band-zero left navy crumbs at the tips.
        radius = float(radius) + max(3.0, min(hh, ww) * 0.10)
        disc = np.zeros((hh, ww), dtype=np.uint8)
        cv2.circle(
            disc, (int(round(cx)), int(round(cy))), int(round(radius)), 255, -1
        )
        if not disc.any():
            return False
        outer = cv2.dilate(disc, np.ones((9, 9), np.uint8), iterations=2)
        ring = (outer > 0) & (disc == 0)
        if int(ring.sum()) < 24:
            ring = rim & (disc == 0)
        ring_px = crop[ring]
        if len(ring_px) < 8:
            ring_px = crop[rim]
        if len(ring_px) < 8:
            return False
        local = np.median(ring_px.astype(np.float32), axis=0)
        ring_std = np.maximum(ring_px.astype(np.float32).std(axis=0), 1.5)
        ys, xs = np.where(disc > 0)
        rng = np.random.RandomState(int(cx) * 1000 + int(cy))
        noise = rng.normal(0.0, 1.0, size=(len(ys), 3)).astype(np.float32)
        filled = np.clip(local + noise * ring_std * 0.55, 0, 255).astype(np.uint8)
        healed_rgb = crop.copy()
        healed_rgb[ys, xs] = filled
        yy, xx = np.ogrid[:hh, :ww]
        dist = np.sqrt((xx - float(cx)) ** 2 + (yy - float(cy)) ** 2)
        feather = max(3.0, radius * 0.22)
        alpha = np.clip((radius - dist) / feather, 0.0, 1.0).astype(np.float32)
        alpha = np.where(disc > 0, alpha, 0.0)
        blended = crop.astype(np.float32)
        for c in range(3):
            blended[:, :, c] = (
                alpha * healed_rgb[:, :, c] + (1.0 - alpha) * blended[:, :, c]
            )
        healed_rgb = np.clip(blended, 0, 255).astype(np.uint8)
        hr = healed_rgb[:, :, 0].astype(np.int16)
        hg = healed_rgb[:, :, 1].astype(np.int16)
        hb = healed_rgb[:, :, 2].astype(np.int16)
        hlum = 0.2126 * hr + 0.7152 * hg + 0.0722 * hb
        crumb = (disc > 0) & (
            ((hr > 110) & (hg < 130) & (hb < 130) & (hr > hg + 15))
            | ((hb > hg + 10) & (hb > hr + 10) & (hb < 160) & (hlum < 140))
            | (hlum < med_lum - 28.0)
        )
        if med_lum < 160.0:
            crumb = crumb | (
                (disc > 0)
                & (hlum >= 170)
                & ((healed_rgb.max(axis=2) - healed_rgb.min(axis=2)) < 45)
            )
        if crumb.any():
            healed_rgb[crumb] = np.clip(local, 0, 255).astype(np.uint8)
        arr[y0:y1, x0:x1] = healed_rgb
        out = PILImage.fromarray(arr, "RGB")
        buf = BytesIO()
        out.save(buf, format="PNG", optimize=True)
        try:
            page.replace_image(target, stream=buf.getvalue())
        except Exception:
            doc.update_stream(target, buf.getvalue())
        return True

    def _pdf_sample_sun_shirt_artwork_fabric(
        self,
        page,
        cover: tuple[float, float, float, float],
        fabric_rgb: tuple[int, int, int],
    ) -> tuple[int, int, int]:
        """Sample Paula Artwork plate fabric from corner patches (not page white).

        Catalog RGB can drift from the sheet (River Mist catalog was gray-blue
        while the plate is ``[185, 209, 232]``). Corner patches sit on the fabric
        plate; the center holds the baked logo and must be skipped.
        """
        import numpy as np

        cx, cy, cw, ch = cover
        if cw < 8 or ch < 8:
            return tuple(int(v) for v in fabric_rgb)

        samples: list = []
        # Inset corner patches — avoid page-white gutters and the center logo.
        for fx, fy in ((0.14, 0.10), (0.72, 0.10), (0.14, 0.72), (0.72, 0.72)):
            pw = max(24.0, cw * 0.12)
            ph = max(24.0, ch * 0.10)
            patch = (cx + cw * fx, cy + ch * fy, pw, ph)
            rect = self._pdf_rect(patch)
            try:
                pix = page.get_pixmap(
                    matrix=__import__("fitz").Matrix(2.0, 2.0),
                    clip=rect,
                    alpha=False,
                )
            except Exception:
                continue
            rgb = (
                np.frombuffer(pix.samples, dtype=np.uint8)
                .reshape(pix.height, pix.width, 3)
                .astype(np.float32)
            )
            lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
            r = rgb[:, :, 0]
            g = rgb[:, :, 1]
            b = rgb[:, :, 2]
            red = (r > 120) & (g < 130) & (b < 130) & (r > g + 15)
            white = lum >= 230
            keep = ~red & ~white
            if int(keep.sum()) < 16:
                continue
            samples.append(np.median(rgb[keep], axis=0))

        if not samples:
            return tuple(int(v) for v in fabric_rgb)
        med = np.median(np.stack(samples, axis=0), axis=0)
        return (int(med[0]), int(med[1]), int(med[2]))

    def _pdf_wipe_sun_shirt_draw_mark(
        self,
        page,
        box: tuple[float, float, float, float],
        fabric_rgb: tuple[int, int, int],
    ) -> None:
        """Clear tech-pack chest sample into local hoodie-body fill.

        Catalog NRF RGB often mismatches Paula's flat body (e.g. Navy 411 catalog
        26,39,68 vs sheet ~11,32,57), so a catalog rect reads as a container box.
        Sample the rim, redact with line-art removal, then stamp.
        """
        import fitz
        import numpy as np

        rect = self._pdf_rect(box)
        if rect.width < 2 or rect.height < 2:
            return
        pad_pt = max(10.0, min(rect.width, rect.height) * 0.2)
        sample = fitz.Rect(
            rect.x0 - pad_pt,
            rect.y0 - pad_pt,
            rect.x1 + pad_pt,
            rect.y1 + pad_pt,
        )
        zoom = 3.0
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=sample, alpha=False)
        rgb = (
            np.frombuffer(pix.samples, dtype=np.uint8)
            .reshape(pix.height, pix.width, 3)
            .copy()
        )
        hh, ww = int(rgb.shape[0]), int(rgb.shape[1])
        r = rgb[:, :, 0].astype(np.int16)
        g = rgb[:, :, 1].astype(np.int16)
        b = rgb[:, :, 2].astype(np.int16)
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        band = max(3, int(pad_pt * zoom * 0.85))
        rim = np.zeros((hh, ww), dtype=bool)
        rim[:band, :] = True
        rim[-band:, :] = True
        rim[:, :band] = True
        rim[:, -band:] = True
        # Skip sample mark ink and near-white page.
        red = (r > 120) & (g < 130) & (b < 130) & (r > g + 15)
        bright = lum >= 230
        fabric_rim = rim & ~red & ~bright
        if fabric_rim.any():
            med = np.median(rgb[fabric_rim].astype(np.float32), axis=0)
            fill = (int(med[0]), int(med[1]), int(med[2]))
        else:
            fill = tuple(int(v) for v in fabric_rgb)
        # Do NOT use REMOVE_IF_TOUCHED here — the hoodie body is one large path
        # that "touches" the chest rect and would wipe the whole garment white.
        # Redact pixels + opaque fill on top covers the sample without killing paths.
        self._pdf_redact_fill(page, box, fill, remove_line_art=False)
        self._pdf_fill_rect(page, box, fill)

    def _pdf_overlay_sun_shirt_fabric_swatch(
        self,
        page,
        job: JobSpec,
        page_index: int,
    ) -> None:
        """Paint the Fabric Colors outer chip with the active catalog fabric RGB."""
        layout = sun_shirt_fabric_swatch_layout(page_index)
        swatch = layout.get("swatch")
        if not swatch:
            return
        self._pdf_fill_rect(page, swatch, job.fabric_rgb)

    def _pdf_overlay_sun_shirt_logo_swatch(
        self,
        page,
        job: JobSpec,
        page_index: int,
    ) -> None:
        """Replace Paula's three Logo/Graphic chips with the active print color only."""
        layout = sun_shirt_logo_swatch_layout(page_index)
        wipe = layout.get("wipe")
        swatch = layout.get("swatch")
        label_box = layout.get("label")
        if not wipe or not swatch or not label_box:
            return

        fill = sun_shirt_logo_fill_rgb(job.logo_color_name)
        logo_rgb = (128, 128, 128) if fill is None else fill

        self._pdf_redact_fill(page, wipe, (255, 255, 255))
        if is_full_color_logo(job.logo_color_name):
            self._pdf_draw_cmyk_swatch(page, swatch)
        else:
            self._pdf_fill_rect(page, swatch, logo_rgb)
            if max(logo_rgb) > 210:
                page.draw_rect(
                    self._pdf_rect(swatch),
                    color=self._pdf_rgb((35, 35, 35)),
                    fill=None,
                    width=1.0,
                )
        x, y, _w, h = label_box
        page.insert_text(
            (x, y + h * 0.72),
            logo_sheet_label(job.logo_color_name),
            fontsize=float(layout.get("font_pt") or 32),
            fontname="hebo",
            color=self._pdf_rgb(NAVY),
        )

    def render_standard_canvas(self, job: JobSpec, logo: PILImage.Image | None) -> bytes:
        """Umbrella worksheets — full-page raster stamp via ReportLab."""
        buffer = BytesIO()
        family = self._job_family(job)
        first_pages = STYLE_PAGES.get(job.product_keys[0], [1]) if job.product_keys else [1]
        w, h = self._page_spec(family, first_pages[0])["size_pts"]
        c = canvas.Canvas(buffer, pagesize=(w, h))
        c.setTitle(worksheet_filename(job.client, job.year, family).replace(".pdf", ""))
        c.setAuthor("Weatherman Virtual Mockup Creator")
        c.setSubject("PRODUCTION WORKSHEET")

        for page_no, _title, page in self.iter_job_pages(job, logo):
            spec = self._page_spec(family, page_no)
            c.setPageSize(spec["size_pts"])
            self._draw_full_page(c, page, spec["size_pts"])
            c.showPage()

        c.save()
        return buffer.getvalue()

    def render_backpack_with_pdf_template(
        self,
        job: JobSpec,
        logo: PILImage.Image | None,
    ) -> bytes:
        """Venture Dry Pack — Paula page + client logo on Front / GS / Artwork.

        ``BACKPACK_STATIC_PAGE_MAP`` supplies the 1:1 page. Baked Proper is
        always cleared from Front View + Graphic Sample; the uploaded mark is
        stamped there (and on the Artwork card) when present. Logo/Graphic
        Colors swatch follows the sidebar. Falls back to the raster pipeline
        if the v2 PDF is missing.
        """
        import fitz

        pdf_path = backpack_v2_pdf_path()
        if pdf_path is None:
            return self.render_standard_canvas(job, logo)

        fill = backpack_logo_fill_rgb(job.logo_color_name)
        mark = None
        if logo is not None:
            mark = self.renderer.prepare_logo(
                logo, job.resolved_knockout(), fill_rgb=fill, hard_edge=True
            )

        page_index = resolve_backpack_v2_page_index(job.panel_config, job.fabric_name)
        src = fitz.open(pdf_path)
        try:
            if page_index < 0 or page_index >= src.page_count:
                page_index = 0
            doc = fitz.open()
            doc.insert_pdf(src, from_page=page_index, to_page=page_index)
        finally:
            src.close()

        page = doc[0]
        spec = self._page_spec("backpack", 1)

        # Wipe Paula's navy "Proper Brands …" project chip into header ground.
        self._pdf_clear_header_chip(page, spec)
        # Sidebar ticket fields (Paula values may be stale / option-specific).
        self._pdf_overlay_header(page, spec, job)

        # Clear baked Proper; stamp client logo on Front View + Graphic Sample.
        self._pdf_overlay_backpack_client_logos(page, job, mark)

        # Placement-aware callouts — Paula pages bake stale Option #N / "upper center".
        place = resolve_backpack_placement(job.panel_config)
        place_key = str(place.get("key") or "upper_center")
        self._pdf_overlay_option_number(page, place_key)
        self._pdf_overlay_place_callout(page, place)

        # Artwork preview box — fabric plate always; stamp only when mark exists.
        art_slot = next(
            (s for s in spec.get("logos") or [] if str(s.get("erase") or "") == "artwork"),
            None,
        )
        if art_slot:
            self._pdf_overlay_artwork_card(page, art_slot, mark, job)

        # Logo/Graphic Colors swatch + label only (fabric swatch stays Paula's).
        self._pdf_overlay_logo_swatch(page, spec, job)

        meta = doc.metadata or {}
        meta.update(
            {
                "title": worksheet_filename(job.client, job.year, "backpack").replace(".pdf", ""),
                "author": "Weatherman Virtual Mockup Creator",
                "subject": "PRODUCTION WORKSHEET",
                "keywords": (
                    f"placement={job.panel_config};"
                    f"fabric={job.fabric_name};"
                    f"logo={job.logo_color_name};"
                    f"paula_option=#{page_index + 1}"
                ),
            }
        )
        doc.set_metadata(meta)
        out = doc.tobytes(deflate=True, garbage=3)
        doc.close()
        return out

    @staticmethod
    def _pdf_rect(box: tuple[float, float, float, float]):
        import fitz

        x, y, w, h = box
        return fitz.Rect(float(x), float(y), float(x + w), float(y + h))

    @staticmethod
    def _pdf_rgb(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
        return (rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)

    def _pdf_fill_rect(self, page, box: tuple[float, float, float, float], rgb: tuple[int, int, int]) -> None:
        page.draw_rect(self._pdf_rect(box), color=None, fill=self._pdf_rgb(rgb), width=0)

    def _pdf_png_bytes(self, image: PILImage.Image) -> bytes:
        buf = BytesIO()
        image.convert("RGBA").save(buf, format="PNG", optimize=True)
        return buf.getvalue()

    def _pdf_fitted_mark(
        self,
        mark: PILImage.Image,
        box: tuple[float, float, float, float],
        *,
        rotate: float = 0.0,
        fit_pad: float = 0.0,
        crisp: bool = False,
        crisp_threshold: int = 96,
        rotate_after_fit: bool = False,
    ) -> PILImage.Image | None:
        """Fit/rotate a prepared mark into a PDF-point box; returns RGBA at ~2× for sharpness.

        ``rotate_after_fit`` (backpack Front View): scale into the badge first,
        then apply the Proper panel tilt so wide marks keep badge size.
        """
        _x, _y, w, h = box
        if w < 1 or h < 1:
            return None
        art = mark.convert("RGBA")
        bbox = art.getchannel("A").getbbox()
        if bbox:
            art = art.crop(bbox)
        if art.width < 1 or art.height < 1:
            return None
        angle = float(rotate or 0.0)
        if angle and not rotate_after_fit:
            art = art.rotate(angle, expand=True, resample=PILImage.Resampling.BICUBIC)
        pad = max(0.0, min(0.45, float(fit_pad)))
        # Render at template DPI so vector pages stay crisp when zoomed.
        px_w = max(1, int(round(w * (1.0 - pad) * SCALE)))
        px_h = max(1, int(round(h * (1.0 - pad) * SCALE)))
        fitted = fit_logo_uniform(
            art, px_w, px_h, crisp=crisp, crisp_threshold=crisp_threshold
        )
        if angle and rotate_after_fit:
            # Panel tilt after fit — expand so corners stay intact; placement
            # centers on the badge so size matches Proper's foreshortened mark.
            fitted = fitted.rotate(
                angle, expand=True, resample=PILImage.Resampling.BICUBIC
            )
        return fitted

    def _pdf_insert_mark(
        self,
        page,
        box: tuple[float, float, float, float],
        mark: PILImage.Image | None,
        *,
        rotate: float = 0.0,
        fit_pad: float = 0.0,
        crisp: bool = False,
        crisp_threshold: int = 96,
        rotate_after_fit: bool = False,
        fit_inside_box: bool = False,
    ) -> None:
        if mark is None:
            return
        fitted = self._pdf_fitted_mark(
            mark,
            box,
            rotate=rotate,
            fit_pad=fit_pad,
            crisp=crisp,
            crisp_threshold=crisp_threshold,
            rotate_after_fit=rotate_after_fit,
        )
        if fitted is None:
            return
        x, y, w, h = box
        fw = fitted.width / SCALE
        fh = fitted.height / SCALE
        # rotate_after_fit expands the RGBA canvas; without a uniform shrink-to-box
        # the Front View stamp reads wider than the Graphic Sample fit.
        if fit_inside_box and fw > 1e-6 and fh > 1e-6:
            scale = min(w / fw, h / fh)
            fw *= scale
            fh *= scale
        cx, cy = x + w / 2.0, y + h / 2.0
        ox, oy = cx - fw / 2.0, cy - fh / 2.0
        rect = self._pdf_rect((ox, oy, fw, fh))
        page.insert_image(rect, stream=self._pdf_png_bytes(fitted), keep_proportion=True, overlay=True)

    def _pdf_clear_header_chip(self, page, spec: dict) -> None:
        """Remove Paula's navy project-chip & top-right PRODUCTION WORKSHEET badge."""
        chip = spec.get("chip")
        if chip and spec.get("clear_chip"):
            # Slight pad so AA fringe of the navy rect does not remain.
            x, y, w, h = chip
            wipe = (x - 2.0, y - 2.0, w + 4.0, h + 4.0)
            self._pdf_redact_fill(page, wipe, HEADER_BG)
        # Always remove PRODUCTION WORKSHEET + sheet number per Paula review.
        self._pdf_redact_fill(page, _PAULA_WORKSHEET_BADGE, HEADER_BG)

    def _pdf_overlay_worksheet_number(self, page, spec: dict) -> None:
        """Clear top-right PRODUCTION WORKSHEET badge (numbers removed per Paula)."""
        _ = spec
        self._pdf_redact_fill(page, _PAULA_WORKSHEET_BADGE, HEADER_BG)

    def _pdf_draw_cmyk_swatch(
        self,
        page,
        box: tuple[float, float, float, float],
    ) -> None:
        """Draw Paula's 4-triangle CMYK Full Color Print icon inside ``box``."""
        import fitz

        x, y, w, h = (float(v) for v in box)
        # Crisp square icon matching Paula's Illustrator CMYK swatch, centered vertically.
        size = min(w, h * 1.15)
        sx = x
        sy = y + (h - size) / 2.0
        tl = fitz.Point(sx, sy)
        tr = fitz.Point(sx + size, sy)
        br = fitz.Point(sx + size, sy + size)
        bl = fitz.Point(sx, sy + size)
        mid = fitz.Point(sx + size / 2.0, sy + size / 2.0)
        # Left = Cyan, Top = Magenta, Right = Yellow, Bottom = Black
        tris = (
            ([tl, mid, bl], (0, 174, 239)),
            ([tl, tr, mid], (236, 0, 140)),
            ([tr, br, mid], (255, 242, 0)),
            ([bl, mid, br], (0, 0, 0)),
        )
        shape = page.new_shape()
        for pts, rgb in tris:
            shape.draw_polyline(pts + [pts[0]])
            shape.finish(fill=self._pdf_rgb(rgb), color=None, closePath=True)
        shape.draw_rect(fitz.Rect(sx, sy, sx + size, sy + size))
        shape.finish(color=self._pdf_rgb((160, 160, 165)), fill=None, width=0.8)
        shape.commit(overlay=True)

    def _pdf_overlay_header(self, page, spec: dict, job: JobSpec) -> None:
        fields = spec.get("header_fields") or {}
        values = {
            "request_date": job.request_date or "—",
            "last_update": job.last_update or "—",
            "project_owner": job.project_owner or "—",
            "print_order": job.print_order or "—",
        }
        for key, box in fields.items():
            text = str(values.get(key) or "—")
            # Redact any baked Paula value text seamlessly into header ground.
            self._pdf_redact_fill(page, box, HEADER_BG)
            x, y, _w, h = box
            # insert_text baseline ~0.75em from top of line box
            page.insert_text(
                (x + 4.0, y + h * 0.72),
                text,
                fontsize=30,
                fontname="helv",
                color=self._pdf_rgb(NAVY),
            )

    def _pdf_overlay_chip(self, page, spec: dict, job: JobSpec) -> None:
        """Legacy navy chip painter — unused when ``clear_chip`` is set on the spec."""
        chip = spec.get("chip")
        if not chip or spec.get("clear_chip"):
            return
        self._pdf_fill_rect(page, chip, NAVY)
        x, y, _w, h = chip
        label = f"{(job.client or 'Client').strip()} {job.year}"
        page.insert_text(
            (x + 24.0, y + h * 0.62),
            label,
            fontsize=34,
            fontname="helv",
            color=(1, 1, 1),
        )

    def _pdf_overlay_colors(self, page, spec: dict, job: JobSpec) -> None:
        colors = spec.get("colors")
        if not colors:
            return
        fabric = job.fabric_rgb
        logo_rgb = logo_color_rgb(job.logo_color_name)
        self._pdf_fill_rect(page, colors["fabric_swatch"], fabric)
        if is_full_color_logo(job.logo_color_name):
            self._pdf_fill_rect(page, colors["logo_swatch"], (255, 255, 255))
            self._pdf_draw_cmyk_swatch(page, colors["logo_swatch"])
        else:
            self._pdf_fill_rect(page, colors["logo_swatch"], logo_rgb)
            if max(logo_rgb) > 210:
                page.draw_rect(
                    self._pdf_rect(colors["logo_swatch"]),
                    color=self._pdf_rgb((35, 35, 35)),
                    fill=None,
                    width=1.0,
                )
        # Wipe + rewrite labels
        for box, text in (
            (colors["fabric_label"], fabric_sheet_label(job.fabric_name)),
            (colors["logo_label"], logo_sheet_label(job.logo_color_name)),
        ):
            self._pdf_fill_rect(page, box, (255, 255, 255))
            x, y, _w, h = box
            page.insert_text(
                (x, y + h * 0.72),
                text,
                fontsize=float(colors.get("font_pt") or 32),
                fontname="hebo",
                color=self._pdf_rgb(NAVY),
            )

    def _pdf_overlay_logo_swatch(self, page, spec: dict, job: JobSpec) -> None:
        """Update only Logo/Graphic Colors swatch + label (backpack static path)."""
        colors = spec.get("colors")
        if not colors or "logo_swatch" not in colors or "logo_label" not in colors:
            return
        fill = backpack_logo_fill_rgb(job.logo_color_name)
        if is_full_color_logo(job.logo_color_name) or fill is None:
            self._pdf_fill_rect(page, colors["logo_swatch"], (255, 255, 255))
            self._pdf_draw_cmyk_swatch(page, colors["logo_swatch"])
        else:
            logo_rgb = fill
            self._pdf_fill_rect(page, colors["logo_swatch"], logo_rgb)
            if max(logo_rgb) > 210:
                page.draw_rect(
                    self._pdf_rect(colors["logo_swatch"]),
                    color=self._pdf_rgb((35, 35, 35)),
                    fill=None,
                    width=1.0,
                )
        label_box = colors["logo_label"]
        self._pdf_fill_rect(page, label_box, (255, 255, 255))
        x, y, _w, h = label_box
        page.insert_text(
            (x, y + h * 0.72),
            logo_sheet_label(job.logo_color_name),
            fontsize=float(colors.get("font_pt") or 32),
            fontname="hebo",
            color=self._pdf_rgb(NAVY),
        )

    def _pdf_recolor_baked_logos_inplace(
        self,
        page,
        job: JobSpec,
        fill_rgb: tuple[int, int, int],
    ) -> None:
        """Recolor Paula's baked Proper ink on Front View + tech-pack GS.

        Uses a transparent PNG overlay (glyph pixels only) so mid-tone fabrics
        like Sage never get a filled rectangle. Boxes stay locked to the static
        page map — no heal, wipe, or coordinate shifts.
        """
        place = resolve_backpack_placement(job.panel_config)
        place_key = str(place.get("key") or "upper_center")
        front = get_backpack_pdf_front_slot(job.fabric_name, place_key)
        # Prefer cover (tight pad around glyphs) so tip-of-letter ink is not clipped;
        # overlay stays transparent outside white ink so fabric is never filled.
        front_box = front.get("cover") or front.get("box")
        if front_box:
            # +10pt pad catches glyph tips that sit just outside the measured cover.
            fx, fy, fw, fh = (float(v) for v in front_box)
            front_box = (fx - 10.0, fy - 8.0, fw + 20.0, fh + 16.0)
            self._pdf_recolor_logo_ink_box(page, front_box, fill_rgb)
        gs_box = backpack_pdf_baked_gs_cover(place_key)
        if gs_box:
            self._pdf_recolor_logo_ink_box(page, gs_box, fill_rgb)

    def _pdf_recolor_logo_ink_box(
        self,
        page,
        box: tuple[float, float, float, float],
        fill_rgb: tuple[int, int, int],
    ) -> None:
        """Overlay ``fill_rgb`` on near-white ink inside ``box`` (transparent elsewhere)."""
        import fitz

        x, y, w, h = (float(v) for v in box)
        if w < 1 or h < 1:
            return
        rect = fitz.Rect(x, y, x + w, y + h)
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=rect, alpha=False)
        img = PILImage.frombytes("RGB", (pix.width, pix.height), pix.samples)
        overlay = recolor_bright_ink_inplace(img, fill_rgb)
        # Skip empty overlays (no white ink in this box).
        if overlay.getchannel("A").getbbox() is None:
            return
        page.insert_image(
            rect,
            stream=self._pdf_png_bytes(overlay),
            keep_proportion=False,
            overlay=True,
        )

    def _pdf_recolor_front_logo_inplace(
        self,
        page,
        job: JobSpec,
        fill_rgb: tuple[int, int, int],
    ) -> None:
        """Backward-compatible alias — Front View + GS dual recolor."""
        self._pdf_recolor_baked_logos_inplace(page, job, fill_rgb)

    def _pdf_overlay_artwork_card(
        self,
        page,
        slot: dict,
        mark: PILImage.Image | None,
        job: JobSpec,
    ) -> None:
        """Artwork callout — fabric-colored plate (same behavior as sun shirt)."""
        cover = slot.get("cover") or slot.get("box")
        box = slot.get("box") or cover
        if not cover or not box:
            return
        # Match sun shirt / product fabric — never charcoal contrast plates.
        bg = tuple(int(v) for v in job.fabric_rgb)
        border = shade_color(bg, 0.88)
        self._pdf_fill_rect(page, cover, bg)
        page.draw_rect(
            self._pdf_rect(cover),
            color=self._pdf_rgb(border),
            fill=None,
            width=1.5,
        )
        self._pdf_insert_mark(
            page,
            box,
            mark,
            rotate=float(slot.get("rotate") or 0),
            fit_pad=float(slot.get("fit_pad") or 0.14),
            crisp=bool(slot.get("crisp")),
        )

    @staticmethod
    def _pdf_union_boxes(
        a: tuple[float, float, float, float],
        b: tuple[float, float, float, float],
        *rest: tuple[float, float, float, float],
    ) -> tuple[float, float, float, float]:
        boxes = (a, b, *rest)
        xs0, ys0, xs1, ys1 = [], [], [], []
        for box in boxes:
            x, y, w, h = (float(v) for v in box)
            xs0.append(x)
            ys0.append(y)
            xs1.append(x + w)
            ys1.append(y + h)
        x0, y0 = min(xs0), min(ys0)
        return (x0, y0, max(xs1) - x0, max(ys1) - y0)

    def _pdf_overlay_backpack_client_logos(
        self,
        page,
        job: JobSpec,
        mark: PILImage.Image | None,
    ) -> None:
        """Wipe baked Proper on Front + GS, then stamp the client mark when present.

        Graphic Sample draw boxes are the single source of truth. Front View
        photo stamps use the same GS bounding box mapped through the fabric
        Proper-badge transform so Upper / Center / Lower-right stay aligned.
        """
        place = resolve_backpack_placement(job.panel_config)
        place_key = str(place.get("key") or "upper_center")
        fabric = tuple(int(v) for v in job.fabric_rgb)

        # 1) GS artwork box (canonical for the technical drawing).
        draw_box = backpack_pdf_gs_draw_box(place_key)
        art_w, art_h = backpack_artwork_cm(place_key)
        art_aspect = (art_w / art_h) if art_h > 1e-6 else 1.0

        # 2) Front photo slot — GS-mapped for upper/center; measured pocket for LRC.
        front = get_backpack_pdf_front_slot(job.fabric_name, place_key)
        box = front.get("box") or map_backpack_gs_box_to_front(draw_box, job.fabric_name)
        fit_pad = float(
            front.get("fit_pad") if front.get("fit_pad") is not None else 0.08
        )

        # Wipe Front heal zones for this Paula page only. Use tight per-zone
        # boxes (not AABB unions) so Steel Blue inpaint cannot spill past the
        # bag edge as a fabric-colored square.
        for heal in backpack_pdf_front_heal_slots(job.fabric_name, place_key):
            for clear_zone in backpack_pdf_front_heal_boxes(heal):
                self._pdf_clear_backpack_front_photo(
                    page,
                    clear_zone,
                    fabric,
                    force_full=mark is None,
                )

        if mark is not None and box:
            # Shared GS aspect + fit_pad, then Proper panel tilt. Fit first,
            # rotate with expand; never fit_inside_box after (shrinks wide marks).
            stamp_box = _aspect_fit_box(box, art_aspect)
            angle = float(
                front.get("rotate") if front.get("rotate") is not None else 0.0
            )
            self._pdf_insert_mark(
                page,
                stamp_box,
                mark,
                rotate=angle,
                fit_pad=fit_pad,
                crisp=True,
                crisp_threshold=128,
                rotate_after_fit=bool(front.get("rotate_after_fit")) or abs(angle) > 0.1,
                fit_inside_box=False,
            )

        # Lower placements: also clear leftover upper-center GS Proper (no restamp).
        if place_key != "upper_center":
            upper = backpack_pdf_baked_gs_cover("upper_center")
            if upper:
                fill = self._pdf_sample_fill(page, upper, fallback=fabric)
                self._pdf_opaque_wipe(page, upper, fill)

        self._pdf_clear_backpack_gs_vector(page, place_key, draw_box, fabric)
        if mark is not None:
            # GS keeps the artwork-cm box fit; Front-only fit_pad/stamp_scale
            # must not shrink the technical drawing mark.
            self._pdf_insert_mark(
                page,
                draw_box,
                mark,
                fit_pad=0.08,
                crisp=True,
                crisp_threshold=128,
            )

    def _pdf_wipe_backpack_baked_logos(self, page, job: JobSpec) -> None:
        """Remove Paula's baked Proper marks when no client logo is uploaded."""
        self._pdf_overlay_backpack_client_logos(page, job, mark=None)

    def _pdf_clear_backpack_front_photo(
        self,
        page,
        cover: tuple[float, float, float, float],
        fabric: tuple[int, int, int],
        *,
        force_full: bool = False,
    ) -> None:
        """Erase baked Proper from the Front View lifestyle photo.

        Prefers in-place XObject heal (no plate). ``force_full`` only when no
        client mark will be stamped — otherwise ink-only heal avoids a flat
        rectangular badge behind the logo.
        """
        fx, fy, fw, fh = (float(v) for v in cover)
        # Modest pad only — large pads + AABB unions painted past the bag seam.
        padded = (fx - 6.0, fy - 5.0, fw + 12.0, fh + 10.0)
        if self._pdf_heal_backpack_front_photo_bitmap(
            page, padded, force_full=force_full
        ):
            return
        if force_full:
            try:
                self._pdf_heal_region(page, padded, force_full=True)
                return
            except Exception:
                pass
            # Last resort: never opaque-wipe a zone larger than the cover itself
            # (opaque fabric plates are what read as blue/black squares).
            fill = self._pdf_sample_fill(page, cover, fallback=fabric)
            self._pdf_opaque_wipe(page, cover, fill)

    def _pdf_heal_backpack_front_photo_bitmap(
        self,
        page,
        box: tuple[float, float, float, float],
        *,
        force_full: bool = False,
    ) -> bool:
        """Inpaint white Proper glyphs inside the Front View photo XObject."""
        import cv2
        import numpy as np

        cover = self._pdf_rect(box)
        if cover.width < 2 or cover.height < 2:
            return False
        doc = page.parent
        target = None
        img_rect = None
        for info in page.get_images(full=True):
            xref = int(info[0])
            for r in page.get_image_rects(xref):
                if r.intersects(cover) and r.width > 200 and r.height > 100:
                    if target is None or r.width * r.height > img_rect.width * img_rect.height:
                        target = xref
                        img_rect = r
        if target is None or img_rect is None:
            return False

        meta = doc.extract_image(target)
        pil = PILImage.open(BytesIO(meta["image"])).convert("RGB")
        arr = np.array(pil)
        ih, iw = arr.shape[:2]
        sx = iw / float(img_rect.width)
        sy = ih / float(img_rect.height)
        x0 = int(max(0, (cover.x0 - img_rect.x0) * sx))
        y0 = int(max(0, (cover.y0 - img_rect.y0) * sy))
        x1 = int(min(iw, (cover.x1 - img_rect.x0) * sx))
        y1 = int(min(ih, (cover.y1 - img_rect.y0) * sy))
        if x1 - x0 < 4 or y1 - y0 < 4:
            return False

        crop = arr[y0:y1, x0:x1].copy()
        hh, ww = crop.shape[:2]
        r = crop[:, :, 0].astype(np.float32)
        g = crop[:, :, 1].astype(np.float32)
        b = crop[:, :, 2].astype(np.float32)
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        chroma = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
        band = max(2, min(hh, ww) // 8)
        rim = np.zeros((hh, ww), dtype=bool)
        rim[:band, :] = True
        rim[-band:, :] = True
        rim[:, :band] = True
        rim[:, -band:] = True
        if not rim.any():
            return False
        med_lum = float(np.median(lum[rim]))
        # Paula Proper = bright near-white ink on Black/Sage/Steel weave.
        bright = (lum >= max(165.0, med_lum + 28.0)) & (chroma < 55.0)
        # Black bag: slightly lower threshold so pale bevels are caught too.
        pale = (lum >= max(110.0, med_lum + 35.0)) & (chroma < 70.0) & (med_lum < 90.0)
        mask = (bright | pale).astype(np.uint8) * 255
        if int(mask.sum()) < 255 * 20:
            if not force_full:
                return False
            # No client stamp — wipe the whole zone so Proper cannot remain.
            mask[:, :] = 255
        mask = cv2.dilate(mask, np.ones((5, 5), np.uint8), iterations=2)
        bgr = cv2.cvtColor(crop, cv2.COLOR_RGB2BGR)
        healed = cv2.inpaint(bgr, mask, 5, cv2.INPAINT_TELEA)
        out_rgb = cv2.cvtColor(healed, cv2.COLOR_BGR2RGB)
        # Second pass: any leftover bright crumbs → rim fabric.
        olum = (
            0.2126 * out_rgb[:, :, 0].astype(np.float32)
            + 0.7152 * out_rgb[:, :, 1].astype(np.float32)
            + 0.0722 * out_rgb[:, :, 2].astype(np.float32)
        )
        ochroma = out_rgb.max(axis=2) - out_rgb.min(axis=2)
        crumb = (olum >= max(170.0, med_lum + 30.0)) & (ochroma < 50)
        if crumb.any():
            local = np.median(crop[rim].astype(np.float32), axis=0)
            out_rgb[crumb] = np.clip(local, 0, 255).astype(np.uint8)

        arr[y0:y1, x0:x1] = out_rgb
        buf = BytesIO()
        PILImage.fromarray(arr, "RGB").save(buf, format="PNG", optimize=True)
        try:
            page.replace_image(target, stream=buf.getvalue())
        except Exception:
            doc.update_stream(target, buf.getvalue())
        return True

    def _pdf_clear_backpack_gs_vector(
        self,
        page,
        place_key: str,
        draw_box: tuple[float, float, float, float],
        fabric: tuple[int, int, int],
    ) -> None:
        """Wipe Weatherman ghost + Paula baked Proper before stamping client art.

        Always clears the baked GS mark and the bottom Weatherman ghost. Only
        paints a stamp-area plate when the stamp overlaps those marks (e.g.
        lower-right). Raised Option #1 stamps sit on clean fabric under the
        zipper, so wiping there would leave a visible gray plate.
        """
        pad = 8.0
        stamp_cover = (
            draw_box[0] - pad,
            draw_box[1] - pad,
            draw_box[2] + 2 * pad,
            draw_box[3] + 2 * pad,
        )
        baked = backpack_pdf_baked_gs_cover(place_key)
        wm = BACKPACK_PDF_WEATHERMAN_COVER
        stamp_bottom = stamp_cover[1] + stamp_cover[3]
        stamp_top = stamp_cover[1]
        baked_top = baked[1]
        baked_bottom = baked[1] + baked[3]
        overlaps_baked = stamp_bottom >= baked_top - 24 and stamp_top <= baked_bottom + 24
        if place_key == "lower_right_center":
            # Stamp sits beside Weatherman — one combined plate.
            plates = [self._pdf_union_boxes(baked, stamp_cover, wm)]
        elif overlaps_baked:
            plates = [self._pdf_union_boxes(baked, stamp_cover), wm]
        else:
            # Raised upper_center: wipe mid baked + bottom ghost only.
            plates = [baked, wm]
        for plate in plates:
            fill = self._pdf_sample_fill(page, plate, fallback=fabric)
            self._pdf_opaque_wipe(page, plate, fill)

    def _pdf_opaque_wipe(
        self,
        page,
        box: tuple[float, float, float, float],
        rgb: tuple[int, int, int],
    ) -> None:
        """Paint an opaque fabric plate above existing page content (vectors + images)."""
        x, y, w, h = (float(v) for v in box)
        if w < 1 or h < 1:
            return
        plate = PILImage.new("RGB", (max(1, int(w * 2)), max(1, int(h * 2))), rgb)
        page.insert_image(
            self._pdf_rect(box),
            stream=self._pdf_png_bytes(plate),
            keep_proportion=False,
            overlay=True,
        )

    def _pdf_overlay_place_callout(self, page, place: dict) -> None:
        """Rewrite Paula's baked '*artwork on the …' line to match Artwork placement."""
        import fitz

        # Measured on v2 PDF Options pages (identical across #1–#9).
        note_box = (1650.0, 1908.0, 370.0, 60.0)
        place_box = (1650.0, 1960.0, 420.0, 62.0)
        callout = str(place.get("callout") or place.get("label") or "upper center").lower()
        for box in (note_box, place_box):
            page.add_redact_annot(self._pdf_rect(box), fill=(1, 1, 1))
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)
        nx, ny, _nw, nh = note_box
        px, py, _pw, ph = place_box
        page.insert_text(
            (nx, ny + nh * 0.72),
            "*artwork on the",
            fontsize=36,
            fontname="helv",
            color=self._pdf_rgb(NAVY),
        )
        page.insert_text(
            (px, py + ph * 0.72),
            callout,
            fontsize=36,
            fontname="helv",
            color=self._pdf_rgb(NAVY),
        )

    def _pdf_overlay_option_number(self, page, place_key: str) -> None:
        """Strip Paula's baked ``#N`` after Graphic Sample Option.

        Leaves the word ``Option`` (and ``Graphic Sample``) intact — worksheets
        no longer show Option #1 / #4 / #7. ``place_key`` kept for call-site parity.
        """
        import fitz

        _ = place_key
        # Paula lays out ``Option`` then ``#N`` as separate words under Graphic Sample.
        # Wipe only the number — stay right of ``Option`` and below ``Sample``
        # (Sample glyph box ends ~y1739 / x2068; #7 starts ~x1967,y1729).
        number_box = (1960.0, 1740.0, 120.0, 100.0)
        page.add_redact_annot(self._pdf_rect(number_box), fill=(1, 1, 1))
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)

    def _pdf_sample_fill(
        self,
        page,
        cover: tuple[float, float, float, float],
        *,
        fallback: tuple[int, int, int],
    ) -> tuple[int, int, int]:
        """Median fabric color from the cover rim (avoids sampling the baked logo)."""
        import fitz
        import numpy as np

        rect = self._pdf_rect(cover)
        if rect.width < 4 or rect.height < 4:
            return fallback
        pix = page.get_pixmap(matrix=fitz.Matrix(1, 1), clip=rect, alpha=False)
        rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        h, w, _ = rgb.shape
        band = max(1, min(6, h // 8, w // 8))
        rim = np.concatenate(
            [
                rgb[:band, :, :].reshape(-1, 3),
                rgb[-band:, :, :].reshape(-1, 3),
                rgb[:, :band, :].reshape(-1, 3),
                rgb[:, -band:, :].reshape(-1, 3),
            ],
            axis=0,
        )
        # Prefer darker fabric pixels; skip near-white logo crumbs on the rim.
        lum = rim.mean(axis=1)
        dark = rim[lum < 160]
        sample = dark if len(dark) >= 20 else rim
        med = np.median(sample, axis=0)
        return (int(med[0]), int(med[1]), int(med[2]))

    def _pdf_heal_region(
        self,
        page,
        cover: tuple[float, float, float, float],
        *,
        force_full: bool = False,
    ) -> None:
        """Inpaint baked artwork inside ``cover`` and blit the healed patch back.

        Avoids the flat redaction plate that ``add_redact_annot(fill=…)`` leaves on
        photo / line-art fabric.
        """
        import cv2
        import fitz
        import numpy as np

        rect = self._pdf_rect(cover)
        if rect.width < 2 or rect.height < 2:
            return
        zoom = 2.0
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=rect, alpha=False)
        rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3).copy()
        r = rgb[:, :, 0].astype(np.int16)
        g = rgb[:, :, 1].astype(np.int16)
        b = rgb[:, :, 2].astype(np.int16)
        # Paula sample marks are light (white / pale) on fabric.
        bright = (r > 160) & (g > 160) & (b > 160) & (np.abs(r - g) < 40) & (np.abs(g - b) < 40)
        mask = (bright.astype(np.uint8) * 255)
        h, w = mask.shape
        if force_full or int(mask.sum()) < 255 * 40:
            # Wipe the full cover (lower-right needs every baked serif gone).
            mask[:, :] = 255
        mask = cv2.dilate(mask, np.ones((7, 7), np.uint8), iterations=2)
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        healed = cv2.inpaint(bgr, mask, 5, cv2.INPAINT_TELEA)
        out = PILImage.fromarray(cv2.cvtColor(healed, cv2.COLOR_BGR2RGB))
        page.insert_image(
            rect,
            stream=self._pdf_png_bytes(out),
            keep_proportion=False,
            overlay=True,
        )

    def _pdf_overlay_logo_slot(
        self,
        page,
        slot: dict,
        mark: PILImage.Image | None,
        *,
        cover_rgb: tuple[int, int, int],
        heal: bool = True,
        force_full_heal: bool = False,
    ) -> None:
        import fitz

        box = slot.get("box")
        if not box:
            return
        cover = slot.get("cover") or box
        if heal:
            self._pdf_heal_region(page, cover, force_full=force_full_heal)
        else:
            # Solid wipe fallback (vector-only pages / missing OpenCV).
            rect = self._pdf_rect(cover)
            page.add_redact_annot(rect, fill=self._pdf_rgb(cover_rgb))
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
        if mark is not None:
            self._pdf_insert_mark(
                page,
                box,
                mark,
                rotate=float(slot.get("rotate") or 0),
                fit_pad=float(slot.get("fit_pad") or 0.0),
                crisp=bool(slot.get("crisp")),
            )

    def _compose_page(
        self,
        page_no: int,
        job: JobSpec,
        mark: PILImage.Image | None,
        *,
        family: str = "umbrella",
        product_key: str | None = None,
    ) -> PILImage.Image:
        page = self._template(page_no, family)
        base = page.copy()
        try:
            spec = self._page_spec(family, page_no)
            if family == "umbrella" and page_no == 5:
                active_key = (
                    product_key
                    if product_key and style_family(product_key) == "umbrella"
                    else self._umbrella_product_key_for_page(job, 1)
                ) or "walk"
                self._render_umbrella_sleeve_page(page, spec, active_key, job, mark)
                return page
            if family == "umbrella" and page_no == 1:
                active_key = (
                    product_key
                    if product_key and style_family(product_key) == "umbrella"
                    else self._umbrella_product_key_for_page(job, page_no)
                ) or "walk"
                fabric = job.fabric_rgb
                # Restore pristine Paula Top View schematic, then dynamically
                # shade panels for 1 / 2 / 4 / 8 panel configuration.
                self._restore_umbrella_topview_plate(page, base)
                if self._is_light_fabric(fabric):
                    self._clear_umbrella_topview_placeholders(page, spec, fabric)
                    self._draw_topview_strap_hairlines(page)
                self._render_umbrella_topview_panels(page, job, is_golf=False)
                # Authentic per-model studio Front View + optional Sleeve.
                self._render_umbrella_front_studio(page, active_key, job, mark)
                # Vector Panel Sample matching Paula's official per-model specs:
                # true panel proportions, reflective trim, elastic straps, 1:1
                # physical cm-scaled logo, and dynamically aligned factory arrows.
                self._render_umbrella_panel_sample(page, active_key, job, mark)
                self._stamp_colors(page, spec, job)
                self._stamp_header(page, spec, job, product_key=active_key)
                return page
            if family == "backpack":
                # Dynamic front photo + line-art slots for placement × colorway.
                spec = {**spec, "logos": [dict(s) for s in spec["logos"]]}
                place = resolve_backpack_placement(job.panel_config)
                place_key = str(place.get("key") or "upper_center")
                art_w, art_h = backpack_artwork_cm(place_key)
                center = backpack_draw_center(place_key)
                draw_box = _cm_box(*center, art_w, art_h)
                dx, dy, dw, dh = draw_box
                draw_cover = (dx - 70.0, dy - 55.0, dw + 140.0, dh + 110.0)
                # Always wipe the baked upper-center sample mark (M13 / Proper).
                upper_center = backpack_draw_center("upper_center")
                upper_box = _cm_box(*upper_center, 13.3, 3.7)
                ux, uy, uw, uh = upper_box
                upper_cover = (ux - 80.0, uy - 60.0, uw + 160.0, uh + 120.0)
                # Absolute wipe for the Illustrator sample mark (≈ y 2220–2320),
                # independent of the raised upper_center stamp anchor.
                template_sample_box = (880.0, 2185.0, 340.0, 160.0)
                needs_upper_clear = place_key in {"center", "lower_right_center"}
                for idx, slot in enumerate(spec["logos"]):
                    erase = str(slot.get("erase") or "")
                    if erase == "photo":
                        front = self.renderer.get_backpack_front_slot(
                            job.fabric_name,
                            place_key,
                        )
                        # Non-upper placements must also heal the upper photo sample mark.
                        if needs_upper_clear:
                            upper_front = self.renderer.get_backpack_front_slot(
                                job.fabric_name,
                                "upper_center",
                            )
                            # Prefer tight logo box for soft inpaint (Sage/Steel);
                            # Black blanking can use the broader cover.
                            upper_heal = upper_front.get("box") or upper_front.get("cover")
                            if "black" in " ".join(str(job.fabric_name or "").lower().split()):
                                upper_heal = upper_front.get("cover") or upper_heal
                            front = {
                                **front,
                                "extra_covers": [upper_heal] if upper_heal else [],
                            }
                        spec["logos"][idx] = front
                    elif slot.get("clear_default"):
                        covers = [upper_cover, template_sample_box]
                        if needs_upper_clear:
                            covers.append(draw_cover)
                        # Deduplicate while preserving order.
                        seen: set[tuple[float, float, float, float]] = set()
                        uniq: list[tuple[float, float, float, float]] = []
                        for cov in covers:
                            key = tuple(float(v) for v in cov)
                            if key in seen:
                                continue
                            seen.add(key)
                            uniq.append(cov)
                        spec["logos"][idx] = {
                            **slot,
                            "box": draw_box,
                            "cover": draw_cover if needs_upper_clear else upper_cover,
                            "extra_covers": uniq,
                            # Force solid fabric fill on the baked sample plate.
                            "force_fill_covers": [template_sample_box],
                        }
                # Dimension + option callouts — Paula v2 anchors (placement-aware).
                option_tag = backpack_option_label(place_key, job.fabric_name)
                dim_layout = backpack_dim_layout(place_key)
                spec["dim_labels"] = {
                    **dim_layout,
                    "note": (1650.0, 1908.0, 420.0, 60.0),
                    "place_label": (1650.0, 1960.0, 420.0, 62.0),
                    "option": (1670.0, 1729.0, 400.0, 106.0),
                    "option_tag": option_tag,
                }
                spec["placement"] = place
                spec["artwork_cm"] = (art_w, art_h)
            fabric = job.fabric_rgb
            black = FABRIC_COLORS.get("Black (NRF 001)", (30, 30, 30))
            # Photo/sleeve heals sample already-tinted fabric. Running them before
            # recolor left a gray plate (skipped by the lum<95 shift) and leftover
            # bevels that read as a ghost under the new mark.
            # flat is post-recolor so the plate fills with the active fabric RGB
            # (pre-recolor black erase left a charcoal box that missed light fabrics).
            post = {"photo", "sleeve", "plate", "artwork", "flat", "none"}
            for slot in spec["logos"]:
                erase = str(slot.get("erase") or "")
                if erase in post or slot.get("clear_default"):
                    continue
                self._erase_slot(page, slot, black)
            # Backpack always runs mask/native-front path (incl. Black base paste).
            if family == "backpack" or spec.get("recolor_masks"):
                tinted = self.renderer.recolor_backpack_page(
                    page,
                    fabric,
                    fabric_name=job.fabric_name,
                )
                if tinted is not None:
                    page = tinted
                elif fabric != black:
                    page = self._recolor_fabric(
                        page,
                        fabric,
                        regions=[(555, 1830, 890, 1280)],
                        max_lum=125,
                    )
            elif fabric != black:
                # Page-1 Top View and Golf handles/shafts never shift toward fabric.
                exclude = list(spec.get("recolor_exclude_regions") or [])
                if family == "umbrella" and page_no == 1:
                    exclude.append(UMBRELLA_TOPVIEW_REGION)
                page = self._recolor_fabric(
                    page,
                    fabric,
                    regions=spec.get("recolor_regions"),
                    polygons=spec.get("recolor_polys"),
                    max_lum=float(spec.get("recolor_max_lum") or 95),
                    exclude_regions=exclude or None,
                )
            # Artwork preview: high-contrast canvas from logo print color (all families).
            for slot in spec["logos"]:
                if str(slot.get("erase") or "") == "artwork":
                    self._paint_artwork_swatch(page, base, slot, fabric, job=job)
            # Sage/Steel native SKU photos have no baked mark — skip photo inpaint.
            # Black base crop still carries sample M13; cleared via _blank_photo_logo_zone.
            fabric_key = " ".join(str(job.fabric_name or "").lower().split())
            skip_photo_erase = family == "backpack" and (
                "sage" in fabric_key or "steel" in fabric_key or "black" in fabric_key
            )
            for slot in spec["logos"]:
                erase = str(slot.get("erase") or "")
                if erase not in {"photo", "sleeve", "plate", "flat"}:
                    continue
                if skip_photo_erase and erase == "photo":
                    continue
                self._erase_slot(page, slot, fabric)
            # Always wipe backpack default marks on line art — even with no upload.
            # Photo slots: heal cover + any extra_covers (e.g. upper mark when using lower).
            if family == "backpack":
                for slot in spec["logos"]:
                    erase = str(slot.get("erase") or "")
                    covers: list = []
                    primary = slot.get("cover") or slot.get("box")
                    if primary:
                        covers.append(primary)
                    for extra in slot.get("extra_covers") or []:
                        if extra and extra not in covers:
                            covers.append(extra)
                    if not covers:
                        continue
                    if slot.get("clear_default"):
                        # Pale-heal every residual sample zone; solid-fill only the
                        # active stamp box so zipper/mesh line-art is preserved.
                        force_fill = {
                            tuple(float(v) for v in c)
                            for c in (slot.get("force_fill_covers") or [])
                            if c
                        }
                        for cov in covers:
                            is_primary = cov == primary
                            cov_key = tuple(float(v) for v in cov)
                            self._clear_lineart_logo_zone(
                                page,
                                cov,
                                fabric,
                                box=slot.get("box") if is_primary else (
                                    cov if cov_key in force_fill else None
                                ),
                                fill_stamp=is_primary or cov_key in force_fill,
                            )
                    elif erase == "photo":
                        if "black" in fabric_key:
                            for cov in covers:
                                self._blank_photo_logo_zone(page, cov, fabric)
                        else:
                            # Sage/Steel native SKU photos: never wipe the broad
                            # primary cover (destroys fabric). Soft-heal only the
                            # tight upper sample box when switching to lower placement.
                            for cov in slot.get("extra_covers") or []:
                                if cov:
                                    self._inpaint_cover(page, cov)
            geometry_key = self._umbrella_geometry_key(job) if family == "umbrella" else None
            # When Front/closed synthetics replace Walk photos, skip photo/sleeve
            # wipes — a solid fabric fill there left visible white rectangles.
            skip_light_wipe: set[str] = set()
            if geometry_key:
                boxes = UMBRELLA_GEOMETRY_OVERRIDE.get(geometry_key) or {}
                if boxes.get("front"):
                    skip_light_wipe.add("photo")
                if boxes.get("closed"):
                    skip_light_wipe.add("sleeve")
            if family == "umbrella":
                self._wipe_umbrella_sample_marks(
                    page, spec, fabric, skip_erase=skip_light_wipe
                )
                # Always clear the Walk Panel Sample grey artwork plate to fabric.
                self._fill_umbrella_panel_poly(page, spec, fabric)
                if page_no == 1:
                    # Restore pristine Paula Top View schematic (including lower
                    # octagon seams), then dynamically shade selected panel count.
                    self._restore_umbrella_topview_plate(page, base)
                    if self._is_light_fabric(fabric):
                        self._clear_umbrella_topview_placeholders(page, spec, fabric)
                        self._draw_topview_strap_hairlines(page)
                    self._render_umbrella_topview_panels(page, job, is_golf=False)
                elif page_no == 2:
                    self._render_umbrella_topview_panels(page, job, is_golf=True)
            skip_lifestyle_stamp = False
            if geometry_key:
                overlaid = self._overlay_umbrella_product_geometry(
                    page, job, mark, product_key=geometry_key
                )
                # Only skip Walk-plate stamps for slots we actually replaced.
                skip_lifestyle_stamp = bool(
                    overlaid.get("front") or overlaid.get("closed")
                )
            if mark is not None:
                for slot in spec["logos"]:
                    erase = str(slot.get("erase") or "")
                    if skip_lifestyle_stamp and erase in {"photo", "sleeve"}:
                        # Client mark already composited into synthetic lifestyle.
                        continue
                    if (
                        family == "umbrella"
                        and page_no == 2
                        and erase == "sleeve"
                        and not bool(getattr(job, "include_sleeve", False))
                    ):
                        # Optional sleeve toggle OFF: leave Golf closed sleeve blank.
                        continue
                    stamp_slot = slot
                    if family == "umbrella" and erase == "flat":
                        stamp_slot = self._umbrella_flat_slot_with_fit(
                            slot, job, mark
                        )
                    self._stamp_logo(page, stamp_slot, mark, fabric, erase=False)
            self._stamp_colors(page, spec, job)
            active_key = (
                product_key
                if product_key and style_family(product_key) == "umbrella"
                else self._umbrella_product_key_for_page(job, page_no)
            )
            self._stamp_header(page, spec, job, product_key=active_key)
            if family == "umbrella":
                self._stamp_umbrella_panel_dims(page, spec, job, mark=mark)
            # Wipe residual ghost text/lines beside white page ground (umbrella panel).
            for wipe in spec.get("white_wipes") or []:
                self._fill_cover(page, wipe, (255, 255, 255))
            if family == "backpack":
                self._stamp_backpack_dims(page, spec, job)
            return page
        except Exception:
            print("Exporter Error:", traceback.format_exc(), flush=True)
            return base

    @staticmethod
    def _umbrella_geometry_key(job: JobSpec) -> str | None:
        """First selected style that needs synthetic Front / closed lifestyle geometry."""
        for key in job.product_keys:
            if key in UMBRELLA_GEOMETRY_OVERRIDE and style_family(key) == "umbrella":
                return key
        return None

    @staticmethod
    def _umbrella_product_key_for_page(job: JobSpec, page_no: int | None = None) -> str | None:
        """Active umbrella style for the worksheet page (panel dims / flat fit)."""
        for key in job.product_keys:
            if style_family(key) != "umbrella":
                continue
            pages = STYLE_PAGES.get(key) or []
            if page_no is None or page_no in pages or not pages:
                return key
        return next(
            (k for k in job.product_keys if style_family(k) == "umbrella"),
            None,
        )

    def _umbrella_flat_slot_with_fit(
        self,
        slot: dict,
        job: JobSpec,
        mark: PILImage.Image,
    ) -> dict:
        """Scale flat-panel stamp box to Paula max-width / ideal-height sizing."""
        product_key = self._umbrella_product_key_for_page(job)
        if not product_key or mark.width < 1 or mark.height < 1:
            return slot
        printable = umbrella_panel_printable(product_key)
        stamp_w, stamp_h, applied = resolve_umbrella_logo_fit(
            float(mark.width),
            float(mark.height),
            max_width_cm=printable["max_width_cm"],
            zone_height_cm=printable["zone_height_cm"],
            ideal_height_cm=printable["ideal_height_cm"],
            mode=str(getattr(job, "logo_fit_mode", None) or "auto"),
        )
        out = dict(slot)
        out["fit_cm"] = (stamp_w, stamp_h)
        out["zone_cm"] = (
            printable["max_width_cm"],
            printable["zone_height_cm"],
        )
        out["fit_applied"] = applied
        return out

    @staticmethod
    def _is_light_fabric(fabric: tuple[int, int, int]) -> bool:
        return (fabric[0] + fabric[1] + fabric[2]) / 3.0 >= 200.0

    def _wipe_umbrella_sample_marks(
        self,
        page: PILImage.Image,
        spec: dict,
        fabric: tuple[int, int, int],
        *,
        skip_erase: set[str] | None = None,
    ) -> None:
        """Clear baked Proper / weatherman sample marks on light fabrics.

        Photo/sleeve use inpaint (not a solid fabric rectangle) so white canopies
        do not show a flat wipe plate. Flat uses the trap polygon fill.
        """
        if not self._is_light_fabric(fabric):
            return
        skip = skip_erase or set()
        for slot in spec.get("logos") or []:
            erase = str(slot.get("erase") or "")
            if erase in skip or erase not in {"photo", "sleeve", "ink", "flat"}:
                continue
            cover = slot.get("cover") or slot.get("box")
            if erase == "flat":
                poly = slot.get("panel_poly") or spec.get("panel_poly")
                if poly and len(poly) >= 3:
                    self._fill_polygon(page, poly, fabric)
                elif cover:
                    self._fill_cover(page, cover, fabric)
                continue
            if not cover:
                continue
            if erase == "sleeve":
                # White sleeve trips pale-row paper skip — force left clone.
                self._heal_light_sleeve_mark(page, cover)
                continue
            if erase == "photo":
                # Outlier glyphs only — full-rect fills read as plates on white.
                self._heal_light_photo_mark(page, cover, fabric)
                continue
            self._fill_cover(page, cover, fabric)

    def _clear_umbrella_topview_placeholders(
        self,
        page: PILImage.Image,
        spec: dict,
        fabric: tuple[int, int, int],
    ) -> None:
        """On light fabrics, wipe Closing Strap mid-grey fills only.

        WM icons are cleared *after* seam reinforce — wiping them first (and
        skipping that cover in reinforce) erased the south-panel ribs.
        """
        if not self._is_light_fabric(fabric):
            return
        boxes = spec.get("topview_light_wipes") or list(UMBRELLA_TOPVIEW_STRAP_WIPES)
        for box in boxes:
            self._wipe_topview_midgrey(page, tuple(float(v) for v in box))

    def _fill_umbrella_panel_poly(

        self,
        page: PILImage.Image,
        spec: dict,
        fabric: tuple[int, int, int],
    ) -> None:
        """Solid-fill the Walk Panel Sample trap so the baked grey plate is gone."""
        poly = spec.get("panel_poly")
        if not poly:
            for slot in spec.get("logos") or []:
                if str(slot.get("erase") or "") == "flat" and slot.get("panel_poly"):
                    poly = slot.get("panel_poly")
                    break
        if poly and len(poly) >= 3:
            self._fill_polygon(page, poly, fabric)

    def _overlay_umbrella_product_geometry(
        self,
        page: PILImage.Image,
        job: JobSpec,
        mark: PILImage.Image | None,
        *,
        product_key: str,
    ) -> dict[str, bool]:
        """Replace Walk-plate Front / closed photos with catalog geometry.

        Returns which slots were overlaid so the Walk-plate stamp pass can skip
        them (client mark is already composited into the synthetic views).
        Panel Sample is not overlaid — the baked grey plate is cleared via
        ``WALK_PANEL_POLY`` fabric fill instead.
        """
        boxes = UMBRELLA_GEOMETRY_OVERRIDE.get(product_key) or {}
        front_box = boxes.get("front")
        closed_box = boxes.get("closed")
        done = {"front": False, "closed": False, "panel": False}
        if not front_box and not closed_box:
            return done
        fabric = job.fabric_rgb
        n = int((product_specs().get(product_key) or {}).get("canopy_panels") or 8)
        panels = job.logo_panels(n)
        mode = job.resolved_knockout()
        fit_mode = str(getattr(job, "logo_fit_mode", None) or "auto")

        if front_box:
            fx, fy, fw, fh = _pts(front_box)
            front = self.renderer.render_front_view(
                product_key,
                fabric,
                mark,
                panels,
                mode,
                size=(max(200, fw), max(200, fh)),
                fit_mode=fit_mode,
            )
            self._paste_geometry_overlay(page, front_box, front)
            done["front"] = True

        if closed_box:
            cx, cy, cw, ch = _pts(closed_box)
            closed = self.renderer.render_closed_horizontal(
                product_key,
                fabric,
                mark,
                knockout=mode,
                size=(max(200, cw), max(120, ch)),
            )
            self._paste_geometry_overlay(page, closed_box, closed)
            done["closed"] = True

        return done

    def _paste_geometry_overlay(
        self,
        page: PILImage.Image,
        well: tuple[float, float, float, float],
        asset: PILImage.Image,
        *,
        pad_pt: float = 4.0,
    ) -> None:
        """Fit ``asset`` into ``well`` after clearing the full well to page white.

        Wells must stay clear of Graphic Sizing titles. Clearing the whole well
        removes Walk canopy + Proper wipe plates that footprint-only wipes left
        beside compact Travel/Kids synthetics.
        """
        wx, wy, ww, wh = _pts(well)
        if ww < 8 or wh < 8 or asset.width < 1 or asset.height < 1:
            return
        # Page white — not fabric RGB — so leftover Walk photo cannot show a plate.
        self._fill_cover(page, well, (255, 255, 255))
        scale = min(ww / float(asset.width), wh / float(asset.height))
        tw = max(1, int(round(asset.width * scale)))
        th = max(1, int(round(asset.height * scale)))
        fitted = asset
        if (tw, th) != asset.size:
            fitted = asset.resize((tw, th), PILImage.Resampling.LANCZOS)
        px = wx + (ww - tw) // 2
        py = wy + (wh - th) // 2
        page.paste(fitted, (px, py), fitted)

    def _erase_slot(
        self,
        page: PILImage.Image,
        slot: dict,
        fabric: tuple[int, int, int],
    ) -> None:
        """Remove original artwork in a slot before fabric recolor / restamp."""
        erase = str(slot.get("erase") or "ink")
        cover = slot.get("cover") or slot.get("box")
        if not cover or erase in {"none", ""}:
            return
        # Light fabrics: neighbor clone (never a solid fabric/Telea plate).
        if erase == "photo" and self._is_light_fabric(fabric):
            self._heal_light_photo_mark(page, cover, fabric)
            return
        if erase == "sleeve" and self._is_light_fabric(fabric):
            self._heal_light_sleeve_mark(page, cover)
            return
        if erase == "ink" and self._is_light_fabric(fabric):
            self._fill_cover(page, cover, fabric)
            return
        if erase == "photo":
            self._inpaint_cover(page, cover)
        elif erase == "sleeve":
            # Horizontal photo sleeve: heal pale glyphs only so fabric shading stays.
            self._heal_pale_rows(page, cover)
        elif erase == "ink":
            self._erase_pale_on_fabric(page, cover, fabric, fill=False)
        elif erase == "flat":
            # Clear baked Proper / Weatherman ink only — never a solid cover
            # rectangle (that reads as a lighter plate behind the client stamp).
            poly = slot.get("panel_poly")
            if poly and len(poly) >= 3:
                self._fill_polygon(page, poly, fabric)
            else:
                if self._is_light_fabric(fabric):
                    self._fill_cover(page, cover, fabric)
                else:
                    self._heal_flat_panel_stamp(page, cover, fabric)
        elif erase == "block":
            self._fill_cover(page, cover, fabric)
        elif erase == "artwork":
            pass  # Composited after recolor in _compose_page.
        elif erase == "plate":
            plate = slot.get("plate") or (48, 48, 50)
            self._fill_cover(page, cover, tuple(int(v) for v in plate))
        elif erase == "schematic":
            self._clear_schematic_fill(page, cover, (255, 255, 255))

    def _stamp_logo(
        self,
        page: PILImage.Image,
        slot: dict,
        mark: PILImage.Image,
        fabric: tuple[int, int, int],
        *,
        erase: bool = True,
    ) -> None:
        if erase:
            self._erase_slot(page, slot, fabric)
        if slot.get("stamp") is False or "box" not in slot:
            return
        erase_mode = str(slot.get("erase") or "")
        # Artwork swatch is painted in _paint_artwork_swatch — only stamp the logo here.
        if erase_mode not in {"artwork"}:
            if erase_mode in {"block", "plate"}:
                cover = slot.get("cover") or slot.get("box")
                if cover:
                    fill = fabric
                    if erase_mode == "plate":
                        fill = tuple(int(v) for v in (slot.get("plate") or fabric))
                    self._fill_cover(page, cover, fill)

        x, y, w, h = _pts(slot["box"])
        rotate = float(slot.get("rotate") or 0)
        art = _trim_mark(mark.convert("RGBA"))
        # Force fully transparent backdrop — keep ink only (no dark plate in SVG).
        art = _strip_mark_backdrop(art)
        if art.getchannel("A").getextrema()[1] < 1:
            return
        ink = slot.get("ink")
        if ink:
            art = _recolor_ink(art, tuple(int(v) for v in ink))
        if rotate:
            art = art.rotate(rotate, expand=True, resample=PILImage.Resampling.BICUBIC)
        if art.width < 1 or art.height < 1:
            return
        outline = slot.get("outline")
        outline_px = max(1, int(round(float(slot.get("outline_pt") or 0) * SCALE))) if outline else 0

        # Contrast detection and auto-outline safeguard
        if not outline:
            import numpy as np

            arr_art = np.array(art)
            alpha_mask = arr_art[:, :, 3] > 60
            if alpha_mask.any():
                ink_rgb = arr_art[alpha_mask, :3].mean(axis=0)
                ink_lum = 0.2126 * float(ink_rgb[0]) + 0.7152 * float(ink_rgb[1]) + 0.0722 * float(ink_rgb[2])
                ink_tuple = (
                    int(round(float(ink_rgb[0]))),
                    int(round(float(ink_rgb[1]))),
                    int(round(float(ink_rgb[2]))),
                )
            else:
                ink_lum = 255.0
                ink_tuple = (255, 255, 255)

            slot_bg = fabric
            bg_lum = 0.2126 * float(slot_bg[0]) + 0.7152 * float(slot_bg[1]) + 0.0722 * float(slot_bg[2])
            delta_lum = abs(ink_lum - bg_lum)

            # Skip outlines on the Artwork card once the fabric plate provides contrast.
            if erase_mode != "artwork" and delta_lum < 48.0:
                outline_px = max(1, int(round(1.0 * SCALE)))
                outline = (255, 255, 255) if ink_lum < 128.0 else (120, 120, 120)

        pad = float(slot.get("fit_pad") or 0.0)
        fit_cm = slot.get("fit_cm")
        zone_cm = slot.get("zone_cm")
        if (
            fit_cm
            and zone_cm
            and len(fit_cm) == 2
            and len(zone_cm) == 2
            and float(zone_cm[0]) > 0
            and float(zone_cm[1]) > 0
        ):
            # Paula printable sizing: scale stamp relative to designated zone box.
            fit_w = max(
                1,
                int(
                    round(
                        (w - outline_px * 2)
                        * (float(fit_cm[0]) / float(zone_cm[0]))
                        * (1.0 - pad)
                    )
                ),
            )
            fit_h = max(
                1,
                int(
                    round(
                        (h - outline_px * 2)
                        * (float(fit_cm[1]) / float(zone_cm[1]))
                        * (1.0 - pad)
                    )
                ),
            )
        else:
            fit_w = max(1, int(round((w - outline_px * 2) * (1.0 - pad))))
            fit_h = max(1, int(round((h - outline_px * 2) * (1.0 - pad))))
        # Uniform scale: min(fit_w/w, fit_h/h) — preserves kerning / glyph aspect.
        crisp = bool(slot.get("crisp")) or erase_mode == "flat"
        crisp_thr = int(slot.get("crisp_threshold") or (160 if erase_mode == "flat" else 96))
        art = fit_logo_uniform(
            art, fit_w, fit_h, crisp=crisp, crisp_threshold=crisp_thr
        )
        if outline:
            art = _outline_mark(
                art,
                tuple(int(v) for v in outline),
                outline_px,
                fill=not bool(slot.get("outline_only")),
            )
        quad = slot.get("quad")
        if quad and len(quad) == 4:
            import cv2
            import numpy as np

            # Warp into the quad's bounding box only — a full-page warpPerspective
            # (~4252×6520 RGBA) spikes RSS past Streamlit Cloud's memory limit.
            dst = np.float32([_pt_xy(float(px), float(py)) for px, py in quad])
            x0 = max(0, int(np.floor(float(dst[:, 0].min()))) - 1)
            y0 = max(0, int(np.floor(float(dst[:, 1].min()))) - 1)
            x1 = min(page.width, int(np.ceil(float(dst[:, 0].max()))) + 1)
            y1 = min(page.height, int(np.ceil(float(dst[:, 1].max()))) + 1)
            if x1 - x0 < 2 or y1 - y0 < 2:
                return
            local = dst.copy()
            local[:, 0] -= x0
            local[:, 1] -= y0
            src_w, src_h = art.size
            src = np.float32([[0, 0], [src_w, 0], [src_w, src_h], [0, src_h]])
            matrix = cv2.getPerspectiveTransform(src, local)
            warped = cv2.warpPerspective(
                np.array(art),
                matrix,
                (x1 - x0, y1 - y0),
                flags=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=(0, 0, 0, 0),
            )
            overlay = PILImage.fromarray(warped)
            page.paste(overlay, (x0, y0), overlay)
            return
        px = x + (w - art.width) // 2
        py = y + (h - art.height) // 2
        page.paste(art, (px, py), art)

    def _inpaint_cover(self, page: PILImage.Image, cover: tuple[float, float, float, float]) -> None:
        """Erase original photo-slot art (pale ink plus beveled edges) after recolor.

        Grows a mask from pale glyphs into nearby outliers so baked-in bevels go
        with the letters. A full-rect mask or a median flood left a fabric patch.
        Must run after fabric recolor so leftover ink is compared to the new color.
        """
        import cv2
        import numpy as np

        x, y, w, h = _pts(cover)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(page.width, x + w), min(page.height, y + h)
        if x1 - x0 < 12 or y1 - y0 < 12:
            return
        crop = np.array(page.crop((x0, y0, x1, y1)))
        rgb = crop[:, :, :3]
        lum = rgb.mean(axis=2).astype(np.float32)
        paper = (cv2.blur(lum, (51, 51)) > 232) & (lum > 240)
        body = ~paper
        if not body.any():
            return
        local = float(np.median(lum[body]))
        pale = body & (lum > local + 14)
        grow = body & ((lum > local + 8) | (lum < local - 12) | (np.abs(lum - local) > 16))
        seed = pale.astype(np.uint8) * 255
        if int(seed.max()) == 0:
            seed = (body & (lum < local - 12)).astype(np.uint8) * 255
        grow_u8 = grow.astype(np.uint8) * 255
        kernel = np.ones((3, 3), np.uint8)
        mask = seed
        for _ in range(14):
            nxt = cv2.bitwise_and(cv2.dilate(mask, kernel, iterations=1), grow_u8)
            nxt = cv2.bitwise_or(nxt, mask)
            if int(cv2.countNonZero(cv2.subtract(nxt, mask))) == 0:
                break
            mask = nxt
        if int(mask.max()) == 0:
            return
        mask = cv2.dilate(mask, kernel, iterations=3)
        mask[paper] = 0
        near = cv2.dilate(mask, np.ones((11, 11), np.uint8), iterations=2) > 0
        rgb2 = rgb.astype(np.float32)
        for row in range(lum.shape[0]):
            m = mask[row] > 0
            n = near[row]
            if not (np.any(m) or np.any(n)):
                continue
            keep = (mask[row] == 0) & body[row] & (~n)
            if int(keep.sum()) < 4:
                keep = (mask[row] == 0) & body[row]
            if int(keep.sum()) >= 4:
                fill = np.median(rgb2[row][keep], axis=0)
            elif body[row].any():
                fill = np.median(rgb2[row][body[row]], axis=0)
            else:
                fill = np.median(rgb2[body], axis=0)
            if np.any(m):
                rgb2[row, m] = fill
            row_lum = rgb2[row].mean(axis=1)
            extra = body[row] & n & (np.abs(row_lum - float(fill.mean())) > 6)
            if extra.any():
                rgb2[row, extra] = fill
        crop[:, :, :3] = np.clip(rgb2, 0, 255).astype(np.uint8)
        page.paste(PILImage.fromarray(crop), (x0, y0))

    def _heal_pale_rows(self, page: PILImage.Image, cover: tuple[float, float, float, float]) -> None:
        """Rebuild the closed-sleeve logo band from neighboring fabric shading.

        The official photo has a darker plate plus a beveled white wordmark. Erasing
        only pale pixels left that plate (a visible block on orange, navy, and lilac).
        Each scanline is cloned from fabric immediately left of the slot. The whole
        logo band is replaced (no edge-feather with the original) so the plate and
        beveled Weatherman mark cannot remain as a ghost. Must run after recolor.
        """
        import cv2
        import numpy as np

        x, y, w, h = _pts(cover)
        left_pad = int(40 * SCALE)
        x0 = max(0, x - left_pad)
        y0, y1 = max(0, y), min(page.height, y + h)
        x1 = min(page.width, x + w)
        if x1 - x0 < 12 or y1 - y0 < 8:
            return
        crop = np.array(page.crop((x0, y0, x1, y1)))
        rgb = crop[:, :, :3].astype(np.float32)
        lum = rgb.mean(axis=2)
        paper = (cv2.blur(lum, (51, 51)) > 232) & (lum > 240)
        height, width = lum.shape
        tx0 = x - x0
        if tx0 < 4 or tx0 >= width - 4:
            return
        out = rgb.copy()
        for row in range(height):
            if float(paper[row].mean()) > 0.65:
                continue
            left_band = ~paper[row, :tx0]
            if int(left_band.sum()) < 4:
                continue
            left_lum = lum[row, :tx0][left_band]
            left_med = float(np.median(left_lum))
            left_ok = left_band & (np.abs(lum[row, :tx0] - left_med) < 36)
            if int(left_ok.sum()) < 4:
                left_ok = left_band
            src_idx = np.flatnonzero(left_ok)
            src_idx = src_idx[-min(24, src_idx.size) :]
            out[row, tx0:] = rgb[row, src_idx[np.arange(width - tx0) % src_idx.size]]
        crop[:, :, :3] = np.clip(out, 0, 255).astype(np.uint8)
        page.paste(PILImage.fromarray(crop), (x0, y0))

    def _heal_flat_panel_stamp(
        self,
        page: PILImage.Image,
        cover: tuple[float, float, float, float],
        fabric: tuple[int, int, int],
    ) -> None:
        """Wipe baked Proper / Weatherman under the stamp with local fabric fill.

        Samples the recolored trap rim (not catalog RGB) so the wipe matches the
        panel body — no ghost text and no mismatched charcoal/catalog plate.
        """
        import numpy as np

        x, y, w, h = _pts(cover)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(page.width, x + w), min(page.height, y + h)
        if x1 - x0 < 8 or y1 - y0 < 8:
            return
        crop = np.array(page.crop((x0, y0, x1, y1)).convert("RGB"))
        rgb = crop.astype(np.float32)
        hh, ww = rgb.shape[:2]
        lum = rgb.mean(axis=2)
        chroma = rgb.max(axis=2) - rgb.min(axis=2)
        fabric_a = np.array(fabric, dtype=np.float32)

        band = max(6, min(hh, ww) // 8)
        rim = np.zeros((hh, ww), dtype=bool)
        rim[:band, :] = True
        rim[-band:, :] = True
        rim[:, :band] = True
        rim[:, -band:] = True
        # Skip white page and residual logo ink when sampling the trap tone.
        near_fab = np.linalg.norm(rgb - fabric_a, axis=2) < 60.0
        body = (lum > 35) & (lum < 240) & (chroma < 75)
        pale = (lum >= 200) & (chroma < 40)
        rim_fab = rim & (near_fab | body) & ~pale
        if int(rim_fab.sum()) >= 24:
            local = np.median(rgb[rim_fab], axis=0)
        else:
            # Fallback: sample outside cover on the same row band.
            pad = 40
            sx0, sy0 = max(0, x0 - pad), max(0, y0)
            sx1, sy1 = min(page.width, x1 + pad), min(page.height, y1)
            ring = np.array(page.crop((sx0, sy0, sx1, sy1)).convert("RGB")).astype(
                np.float32
            )
            rl = ring.mean(axis=2)
            rc = ring.max(axis=2) - ring.min(axis=2)
            ok = (rl > 35) & (rl < 240) & (rc < 75) & ~((rl >= 200) & (rc < 40))
            local = (
                np.median(ring[ok], axis=0)
                if int(ok.sum()) >= 24
                else fabric_a.copy()
            )

        fill = (
            int(round(float(local[0]))),
            int(round(float(local[1]))),
            int(round(float(local[2]))),
        )
        # Full cover wipe — removes ghost Proper; local matches recolored trap.
        self._fill_cover(page, cover, fill)

    def _erase_pale_on_fabric(
        self,
        page: PILImage.Image,
        cover: tuple[float, float, float, float],
        fabric: tuple[int, int, int],
        fill: bool = False,
    ) -> None:
        """Erase white/pale marks that sit on fabric, without touching the page."""
        import cv2
        import numpy as np

        x, y, w, h = _pts(cover)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(page.width, x + w), min(page.height, y + h)
        if x1 - x0 < 8 or y1 - y0 < 8:
            return
        crop = np.array(page.crop((x0, y0, x1, y1)))
        rgb = crop[:, :, :3]
        lum = rgb.mean(axis=2)
        chroma = rgb.max(axis=2) - rgb.min(axis=2)
        is_fabric = (lum < 190) & ((chroma > 16) | (lum < 95))
        pale = ((lum > 125) & (chroma < 90)) | ((chroma < 30) & (lum > 48) & (lum < 185))
        pale_u8 = pale.astype(np.uint8) * 255
        fabric_u8 = is_fabric.astype(np.uint8) * 255
        seed = cv2.bitwise_and(cv2.dilate(fabric_u8, np.ones((5, 5), np.uint8), iterations=2), pale_u8)
        mask = seed
        kernel = np.ones((3, 3), np.uint8)
        for _ in range(48):
            nxt = cv2.bitwise_and(cv2.dilate(mask, kernel, iterations=1), pale_u8)
            if int(cv2.countNonZero(cv2.subtract(nxt, mask))) == 0:
                break
            mask = nxt
        if int(mask.max()) == 0:
            return
        mask = cv2.dilate(mask, kernel, iterations=1)
        fabric_px = rgb[(is_fabric) & (mask == 0)]
        local = (
            np.median(fabric_px, axis=0).astype(np.uint8)
            if len(fabric_px)
            else np.array(fabric, dtype=np.uint8)
        )
        if fill:
            rgb[mask > 0] = local
            lum2 = rgb.mean(axis=2)
            chroma2 = rgb.max(axis=2) - rgb.min(axis=2)
            on_product = cv2.blur(lum.astype(np.float32), (25, 25)) < 165
            leftover = (lum2 > 140) & (chroma2 < 70) & on_product
            if leftover.any():
                rgb[leftover] = local
        else:
            bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
            filled = cv2.inpaint(bgr, mask, 5, cv2.INPAINT_TELEA)
            rgb = cv2.cvtColor(filled, cv2.COLOR_BGR2RGB)
        crop[:, :, :3] = rgb
        page.paste(PILImage.fromarray(crop), (x0, y0))

    def _fill_cover(
        self,
        page: PILImage.Image,
        cover: tuple[float, float, float, float],
        fabric: tuple[int, int, int],
    ) -> None:
        """Paint out the original mark with a solid fabric patch, then one logo goes on top."""
        x, y, w, h = _pts(cover)
        draw = ImageDraw.Draw(page)
        draw.rectangle((x, y, x + w, y + h), fill=fabric + (255,))

    def _fill_polygon(
        self,
        page: PILImage.Image,
        poly: list[tuple[float, float]],
        fabric: tuple[int, int, int],
    ) -> None:
        """Fill a PDF-point polygon (e.g. umbrella flat panel trap) with fabric RGB."""
        pts = [_pt_xy(float(px), float(py)) for px, py in poly]
        if len(pts) < 3:
            return
        draw = ImageDraw.Draw(page)
        draw.polygon(pts, fill=fabric + (255,))

    def _heal_light_photo_mark(
        self,
        page: PILImage.Image,
        cover: tuple[float, float, float, float],
        fabric: tuple[int, int, int],
    ) -> None:
        """Erase Proper on light canopies by replacing outlier ink only.

        Full-rect fills (Telea / solid / row flood) read as a plate on white.
        Per-row local fabric median replaces only darker/brighter glyph pixels.
        """
        import cv2
        import numpy as np

        x, y, w, h = _pts(cover)
        grow = max(6, int(round(4 * SCALE)))
        x0, y0 = max(0, x - grow), max(0, y - grow)
        x1, y1 = min(page.width, x + w + grow), min(page.height, y + h + grow)
        if x1 - x0 < 8 or y1 - y0 < 8:
            return
        pad = max(24, int(round(28 * SCALE)))
        sx0, sy0 = max(0, x0 - pad), max(0, y0 - pad)
        sx1, sy1 = min(page.width, x1 + pad), min(page.height, y1 + pad)
        crop = np.array(page.crop((sx0, sy0, sx1, sy1)).convert("RGB"))
        rgb = crop.astype(np.float32)
        lum = rgb.mean(axis=2)
        out = rgb.copy()
        tx0, tx1 = x0 - sx0, x1 - sx0
        ty0, ty1 = y0 - sy0, y1 - sy0
        fabric_a = np.array(fabric, dtype=np.float32)
        mark = np.zeros(lum.shape, dtype=bool)
        for row in range(ty0, ty1):
            left = lum[row, : max(1, tx0)]
            right = lum[row, min(lum.shape[1], tx1) :]
            samples = []
            if left.size:
                samples.append(left)
            if right.size:
                samples.append(right)
            if not samples:
                continue
            local = float(np.median(np.concatenate(samples)))
            band = lum[row, tx0:tx1]
            # Proper / bevels on white: darker or slightly brighter outliers.
            hit = (np.abs(band - local) > 8.0) | (band < local - 6.0)
            if not np.any(hit):
                continue
            mark[row, tx0:tx1] = hit
            keep_l = rgb[row, : max(1, tx0)]
            keep_r = rgb[row, min(rgb.shape[1], tx1) :]
            parts = [p for p in (keep_l, keep_r) if p.size]
            fill = np.median(np.concatenate(parts, axis=0), axis=0) if parts else fabric_a
            cols = np.where(hit)[0] + tx0
            out[row, cols] = fill
        if mark.any():
            # Soft-grow so thin bevel rings disappear with the glyphs.
            grown = cv2.dilate(mark.astype(np.uint8) * 255, np.ones((3, 3), np.uint8), iterations=2) > 0
            extra = grown & (~mark)
            extra[:ty0, :] = False
            extra[ty1:, :] = False
            extra[:, :tx0] = False
            extra[:, tx1:] = False
            if extra.any():
                for row in range(ty0, ty1):
                    cols = np.where(extra[row])[0]
                    if cols.size == 0:
                        continue
                    keep_l = rgb[row, : max(1, tx0)]
                    keep_r = rgb[row, min(rgb.shape[1], tx1) :]
                    parts = [p for p in (keep_l, keep_r) if p.size]
                    fill = np.median(np.concatenate(parts, axis=0), axis=0) if parts else fabric_a
                    out[row, cols] = fill
        page.paste(PILImage.fromarray(np.clip(out, 0, 255).astype(np.uint8)), (sx0, sy0))

    def _heal_light_sleeve_mark(
        self,
        page: PILImage.Image,
        cover: tuple[float, float, float, float],
    ) -> None:
        """Clone left sleeve fabric across the logo band on light fabrics.

        ``_heal_pale_rows`` skips near-white rows as page paper, so weatherman
        survives on White. Always rebuild the cover span from left neighbors.
        """
        import numpy as np

        x, y, w, h = _pts(cover)
        left_pad = int(48 * SCALE)
        x0 = max(0, x - left_pad)
        y0, y1 = max(0, y), min(page.height, y + h)
        x1 = min(page.width, x + w)
        if x1 - x0 < 12 or y1 - y0 < 8:
            return
        crop = np.array(page.crop((x0, y0, x1, y1)).convert("RGB"))
        rgb = crop.astype(np.float32)
        height, width, _ = rgb.shape
        tx0 = x - x0
        if tx0 < 4 or tx0 >= width - 4:
            return
        out = rgb.copy()
        for row in range(height):
            src = rgb[row, :tx0]
            if src.shape[0] < 4:
                continue
            # Tile the rightmost left-fabric samples across the logo band.
            src_idx = np.arange(max(0, src.shape[0] - 32), src.shape[0])
            if src_idx.size < 4:
                src_idx = np.arange(src.shape[0])
            reps = src[src_idx]
            out[row, tx0:] = reps[np.arange(width - tx0) % reps.shape[0]]
        page.paste(PILImage.fromarray(np.clip(out, 0, 255).astype(np.uint8)), (x0, y0))

    def _wipe_topview_midgrey(
        self,
        page: PILImage.Image,
        cover: tuple[float, float, float, float],
    ) -> None:
        """Replace mid-grey strap crumbs with page white; keep navy seam ink."""
        import numpy as np

        x, y, w, h = _pts(cover)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(page.width, x + w), min(page.height, y + h)
        if x1 - x0 < 4 or y1 - y0 < 4:
            return
        crop = np.array(page.crop((x0, y0, x1, y1)).convert("RGB"))
        lum = crop.mean(axis=2)
        chroma = crop.max(axis=2) - crop.min(axis=2)
        plate = (chroma < 40) & (lum > 165) & (lum < 235)
        if not plate.any():
            return
        crop[plate] = (255, 255, 255)
        page.paste(PILImage.fromarray(crop), (x0, y0))

    def _wipe_topview_dark_icons(
        self,
        page: PILImage.Image,
        cover: tuple[float, float, float, float],
    ) -> None:
        """Blank compact WM canopy icons without cutting south-panel seam strokes.

        Keeps thin elongated ink (ribs / rim) and only clears squat icon blobs.
        """
        import cv2
        import numpy as np

        x, y, w, h = _pts(cover)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(page.width, x + w), min(page.height, y + h)
        if x1 - x0 < 4 or y1 - y0 < 4:
            return
        crop = np.array(page.crop((x0, y0, x1, y1)).convert("RGB"))
        lum = crop.mean(axis=2)
        chroma = crop.max(axis=2) - crop.min(axis=2)
        dark = ((chroma < 70) & (lum < 210) & (lum > 15)).astype(np.uint8) * 255
        if int(dark.max()) == 0:
            return
        # Break thin seam bridges so connected-component filter can drop ribs.
        dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        n_labels, labels, stats, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
        keep = np.zeros_like(dark)
        for i in range(1, n_labels):
            bw = int(stats[i, cv2.CC_STAT_WIDTH])
            bh = int(stats[i, cv2.CC_STAT_HEIGHT])
            area = int(stats[i, cv2.CC_STAT_AREA])
            # Icons are compact squarish blobs; seams are long/thin.
            if area < 12 or area > 900:
                continue
            aspect = max(bw, bh) / max(1, min(bw, bh))
            if aspect > 3.2:
                continue
            keep[labels == i] = 255
        if int(keep.max()) == 0:
            return
        keep = cv2.dilate(keep, np.ones((2, 2), np.uint8), iterations=1)
        crop[keep > 0] = (255, 255, 255)
        page.paste(PILImage.fromarray(crop), (x0, y0))

    def _draw_topview_strap_hairlines(self, page: PILImage.Image) -> None:
        """Redraw Closing Strap marks as thin navy strokes after grey-fill wipe."""
        draw = ImageDraw.Draw(page)
        stroke = max(2, int(round(1.6 * SCALE)))
        for x, y, length in UMBRELLA_TOPVIEW_STRAP_HAIRLINES:
            x0, y0 = _pt_xy(float(x), float(y))
            x1 = x0 + int(round(float(length) * SCALE))
            draw.line((x0, y0, x1, y0), fill=NAVY + (255,), width=stroke)

    def _restore_umbrella_topview_plate(
        self,
        page: PILImage.Image,
        base: PILImage.Image,
    ) -> None:
        """Paste the pristine Paula Top View schematic back onto the page.

        Fabric recolor is excluded from this region, but prior light-fabric
        reinforce passes rewrote seams and made White diverge from Black.
        Copying ``base`` keeps both colorways on the same official line art.
        """
        x, y, w, h = _pts(UMBRELLA_TOPVIEW_REGION)
        x0, y0 = max(0, x), max(0, y)
        x1 = min(page.width, min(base.width, x + w))
        y1 = min(page.height, min(base.height, y + h))
        if x1 - x0 < 16 or y1 - y0 < 16:
            return
        page.paste(base.crop((x0, y0, x1, y1)).convert(page.mode), (x0, y0))

    def _clear_umbrella_topview_logo_gore(
        self,
        page: PILImage.Image,
    ) -> None:
        """Replace the static dark-grey Company Logo fill with a crisp highlight.

        ``assets/templates/official/page-1.png`` bakes a dark charcoal (87,87,86)
        trapezoid inside the 3 o'clock canopy band, isolated from all four black
        seams by a clean white gap. On light fabrics, wipe that component to page
        white, draw a uniform light-navy placement trapezoid with a crisp navy
        border, and redraw the navy callout dot + leader line inside the zone.
        """
        import cv2
        import numpy as np

        x, y, w, h = _pts(UMBRELLA_TOPVIEW_LOGO_GORE_BOUNDS)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(page.width, x + w), min(page.height, y + h)
        if x1 - x0 < 8 or y1 - y0 < 8:
            return
        crop = np.array(page.crop((x0, y0, x1, y1)).convert("RGB"))
        nonwhite = (crop.mean(axis=2) < 245).astype(np.uint8) * 255
        n_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
            nonwhite, connectivity=8
        )
        if n_labels > 1:
            areas = stats[1:, cv2.CC_STAT_AREA]
            best = 1 + int(np.argmax(areas))
            if int(stats[best, cv2.CC_STAT_AREA]) >= 2000:
                crop[labels == best] = (255, 255, 255)

        # Draw symmetrical placement trapezoid with uniform subtle fill + navy border.
        poly_local = np.array(
            [
                (_pt_xy(px, py)[0] - x0, _pt_xy(px, py)[1] - y0)
                for px, py in UMBRELLA_TOPVIEW_LOGO_HIGHLIGHT_POLY
            ],
            dtype=np.int32,
        )
        cv2.fillPoly(
            crop,
            [poly_local],
            UMBRELLA_TOPVIEW_LOGO_HIGHLIGHT_FILL,
            lineType=cv2.LINE_AA,
        )
        border_w = max(2, int(round(1.6 * SCALE)))
        cv2.polylines(
            crop,
            [poly_local],
            isClosed=True,
            color=NAVY,
            thickness=border_w,
            lineType=cv2.LINE_AA,
        )
        page.paste(PILImage.fromarray(crop), (x0, y0))

        # Redraw the navy callout dot + horizontal leader cleanly inside the zone.
        draw = ImageDraw.Draw(page)
        cx_pt, cy_pt, r_pt = UMBRELLA_TOPVIEW_LOGO_DOT
        cx, cy = _pt_xy(cx_pt, cy_pt)
        rad = max(2, int(round(r_pt * SCALE)))
        lx1, _ = _pt_xy(UMBRELLA_TOPVIEW_LOGO_LEADER_X1, cy_pt)
        stroke = max(2, int(round(1.0 * SCALE)))
        draw.line((cx, cy, lx1, cy), fill=NAVY + (255,), width=stroke)
        draw.ellipse(
            (cx - rad, cy - rad, cx + rad, cy + rad),
            fill=NAVY + (255,),
        )

    def _render_umbrella_topview_panels(
        self,
        page: PILImage.Image,
        job: JobSpec,
        *,
        is_golf: bool = False,
    ) -> None:
        """Dynamically shade Top View octagon panels for 1 / 2 / 4 / 8 panel configs.

        - 1 Panel:  3 o'clock (0°)
        - 2 Panel:  3 o'clock + 9 o'clock (0°, 180°) — opposite left & right
        - 4 Panel:  4 alternating diagonal panels (45°, 135°, 225°, 315°),
                    avoiding Closing Straps (12:00) and WM Canopy Logo (6:00)
        - 8 Panel:  All 8 panels around the canopy
        """
        import cv2
        import numpy as np

        count = int(getattr(job, "panel_count", 1) or 1)
        if count <= 1:
            angles = [0.0]
        elif count == 2:
            angles = [0.0, 180.0]
        elif count == 4:
            angles = [45.0, 135.0, 225.0, 315.0]
        else:
            angles = [0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0]

        def _rot_poly(
            pts: tuple[tuple[float, float], ...],
            cx_pt: float,
            cy_pt: float,
            deg: float,
        ) -> list[tuple[float, float]]:
            rad = math.radians(deg)
            ca, sa = math.cos(rad), math.sin(rad)
            out: list[tuple[float, float]] = []
            for px, py in pts:
                dx, dy = px - cx_pt, py - cy_pt
                out.append((cx_pt + dx * ca - dy * sa, cy_pt + dx * sa + dy * ca))
            return out

        fabric = job.fabric_rgb
        light_fab = self._is_light_fabric(fabric)

        if not is_golf:
            cx_pt, cy_pt = 1542.61, 1072.51
            base_poly = UMBRELLA_TOPVIEW_LOGO_HIGHLIGHT_POLY
            # 1. Always remove the baked 3 o'clock dark-grey trapezoid cleanly.
            x, y, w, h = _pts(UMBRELLA_TOPVIEW_LOGO_GORE_BOUNDS)
            x0, y0 = max(0, x), max(0, y)
            x1, y1 = min(page.width, x + w), min(page.height, y + h)
            if x1 - x0 >= 8 and y1 - y0 >= 8:
                crop = np.array(page.crop((x0, y0, x1, y1)).convert("RGB"))
                nonwhite = (crop.mean(axis=2) < 245).astype(np.uint8) * 255
                n_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
                    nonwhite, connectivity=8
                )
                if n_labels > 1:
                    areas = stats[1:, cv2.CC_STAT_AREA]
                    best = 1 + int(np.argmax(areas))
                    if int(stats[best, cv2.CC_STAT_AREA]) >= 2000:
                        crop[labels == best] = (255, 255, 255)
                page.paste(PILImage.fromarray(crop), (x0, y0))

            # Clear baked right-side "Company Logo" callout + leader so we draw
            # clean panel-accurate callouts for 1 / 2 / 4 / 8 panels.
            self._fill_cover(page, (1842.0, 1005.0, 175.0, 100.0), (255, 255, 255))

            fill_rgb = UMBRELLA_TOPVIEW_LOGO_HIGHLIGHT_FILL if light_fab else (87, 87, 86)
            border_rgb = NAVY if light_fab else (62, 62, 62)

            # 2. Shade every active panel trapezoid cleanly inside the octagon.
            arr = np.array(page.convert("RGB"))
            border_w = max(2, int(round(1.6 * SCALE)))
            for deg in angles:
                poly_pts = _rot_poly(base_poly, cx_pt, cy_pt, deg)
                pts_px = np.array([_pt_xy(px, py) for px, py in poly_pts], dtype=np.int32)
                if count >= 8 and deg in (90.0, 270.0):
                    # Subtle tint on Closing Straps / WM Logo panels so callouts stay crisp.
                    overlay = arr.copy()
                    cv2.fillPoly(overlay, [pts_px], fill_rgb, lineType=cv2.LINE_AA)
                    mask = np.zeros(arr.shape[:2], dtype=np.uint8)
                    cv2.fillPoly(mask, [pts_px], 255)
                    arr[mask > 0] = (
                        arr[mask > 0].astype(np.float32) * 0.55
                        + overlay[mask > 0].astype(np.float32) * 0.45
                    ).astype(np.uint8)
                else:
                    cv2.fillPoly(arr, [pts_px], fill_rgb, lineType=cv2.LINE_AA)
                cv2.polylines(
                    arr, [pts_px], isClosed=True, color=border_rgb,
                    thickness=border_w, lineType=cv2.LINE_AA,
                )
            page.paste(PILImage.fromarray(arr).convert(page.mode))

            # 3. Draw crisp navy callout dot(s), leader(s), and "Company Logo" labels.
            draw = ImageDraw.Draw(page)
            font_lbl = _named_font("Barlow-Regular.ttf", int(30 * SCALE))
            font_sub = _named_font("Barlow-Regular.ttf", int(23 * SCALE))
            dot_col = NAVY + (255,) if light_fab else (255, 255, 255, 255)
            line_col = (120, 124, 134, 255)
            text_col = (105, 108, 118, 255)
            stroke = max(2, int(round(1.2 * SCALE)))
            rad_px = max(4, int(round(4.0 * SCALE)))

            def _dot_and_leader(
                dx_pt: float,
                dy_pt: float,
                end_x_pt: float,
                end_y_pt: float,
                elbow_x_pt: float | None = None,
            ) -> None:
                p0 = _pt_xy(dx_pt, dy_pt)
                p_end = _pt_xy(end_x_pt, end_y_pt)
                if elbow_x_pt is not None:
                    p_mid = _pt_xy(elbow_x_pt, end_y_pt)
                    draw.line([p0, p_mid, p_end], fill=line_col, width=stroke)
                else:
                    draw.line([p0, p_end], fill=line_col, width=stroke)
                draw.ellipse(
                    (p0[0] - rad_px, p0[1] - rad_px, p0[0] + rad_px, p0[1] + rad_px),
                    fill=dot_col,
                    outline=NAVY + (255,),
                    width=max(1, int(round(1.0 * SCALE))),
                )

            if count <= 1:
                _dot_and_leader(1814.0, 1072.5, 1995.0, 1072.5)
                draw.text(_pt_xy(1995.0, 1018.0), "Company", font=font_lbl, fill=text_col, anchor="rm")
                draw.text(_pt_xy(1995.0, 1052.0), "Logo", font=font_lbl, fill=text_col, anchor="rm")
            elif count == 2:
                # Right (3 o'clock)
                _dot_and_leader(1814.0, 1072.5, 1995.0, 1072.5)
                draw.text(_pt_xy(1995.0, 1018.0), "Company", font=font_lbl, fill=text_col, anchor="rm")
                draw.text(_pt_xy(1995.0, 1052.0), "Logo", font=font_lbl, fill=text_col, anchor="rm")
                # Left (9 o'clock)
                _dot_and_leader(1271.0, 1072.5, 1100.0, 1072.5)
                draw.text(_pt_xy(1100.0, 1018.0), "Company", font=font_lbl, fill=text_col, anchor="lm")
                draw.text(_pt_xy(1100.0, 1052.0), "Logo", font=font_lbl, fill=text_col, anchor="lm")
            elif count == 4:
                # Point cleanly into the NE (1:30, 315°) shaded diagonal panel.
                ne_poly = _rot_poly(base_poly, cx_pt, cy_pt, 315.0)
                ne_cx = sum(p[0] for p in ne_poly) / 4.0
                ne_cy = sum(p[1] for p in ne_poly) / 4.0
                _dot_and_leader(ne_cx, ne_cy, 2005.0, ne_cy - 12.0, elbow_x_pt=1848.0)
                draw.text(_pt_xy(2005.0, ne_cy - 66.0), "Company", font=font_lbl, fill=text_col, anchor="rm")
                draw.text(_pt_xy(2005.0, ne_cy - 32.0), "Logo", font=font_lbl, fill=text_col, anchor="rm")
                draw.text(_pt_xy(2005.0, ne_cy + 14.0), "(4 Panels)", font=font_sub, fill=text_col, anchor="rm")
            else:
                _dot_and_leader(1814.0, 1072.5, 2005.0, 1072.5)
                draw.text(_pt_xy(2005.0, 1018.0), "Company", font=font_lbl, fill=text_col, anchor="rm")
                draw.text(_pt_xy(2005.0, 1052.0), "Logo", font=font_lbl, fill=text_col, anchor="rm")
                draw.text(_pt_xy(2005.0, 1098.0), "(All 8 Panels)", font=font_sub, fill=text_col, anchor="rm")
            return

        # Golf Page 2 Top View octagon (center 1332.18, 1100.67).
        cx_pt, cy_pt = 1332.18, 1100.67
        golf_base_poly = (
            (1676.0, 975.0),
            (1781.5, 926.5),
            (1781.5, 1275.0),
            (1676.0, 1226.5),
        )
        golf_clear_poly = (
            (1671.0, 971.0),
            (1786.5, 921.5),
            (1786.5, 1280.0),
            (1671.0, 1230.5),
        )
        arr = np.array(page.convert("RGB"))
        # Sample clean interior canopy grey from the 9 o'clock panel.
        sx_px, sy_px = _pt_xy(940.0, 1100.0)
        canopy_bg = tuple(int(v) for v in arr[sy_px, sx_px])
        # First clear the baked 3 o'clock darker trapezoid + leader when 4-panel leaves 3 o'clock blank.
        if 0.0 not in angles:
            p0_px = np.array([_pt_xy(px, py) for px, py in golf_clear_poly], dtype=np.int32)
            cv2.fillPoly(arr, [p0_px], canopy_bg, lineType=cv2.LINE_AA)
            # Clear baked 3 o'clock leader inside gore (stop strictly left of octagon rim x=1827.6).
            lx0, ly0, lw0, lh0 = _pts((1755.0, 1170.0, 68.0, 22.0))
            arr[ly0 : ly0 + lh0, lx0 : lx0 + lw0] = canopy_bg
            # Clear baked "Logo" text + outer leader strictly outside octagon rim (x >= 1832).
            x0, y0, w0, h0 = _pts((1832.0, 1105.0, 210.0, 100.0))
            arr[y0 : y0 + h0, x0 : x0 + w0] = (255, 255, 255)

        shade_rgb = (138, 142, 152)
        border_rgb = (78, 82, 92)
        border_w = max(2, int(round(1.6 * SCALE)))
        for deg in angles:
            if deg == 0.0 and count == 1:
                continue  # Keep Paula's crisp baked 1-panel Golf plate intact.
            poly_pts = _rot_poly(golf_base_poly, cx_pt, cy_pt, deg)
            pts_px = np.array([_pt_xy(px, py) for px, py in poly_pts], dtype=np.int32)
            if count >= 8 and deg in (90.0, 270.0):
                overlay = arr.copy()
                cv2.fillPoly(overlay, [pts_px], shade_rgb, lineType=cv2.LINE_AA)
                mask = np.zeros(arr.shape[:2], dtype=np.uint8)
                cv2.fillPoly(mask, [pts_px], 255)
                arr[mask > 0] = (
                    arr[mask > 0].astype(np.float32) * 0.55
                    + overlay[mask > 0].astype(np.float32) * 0.45
                ).astype(np.uint8)
            else:
                cv2.fillPoly(arr, [pts_px], shade_rgb, lineType=cv2.LINE_AA)
            cv2.polylines(
                arr, [pts_px], isClosed=True, color=border_rgb,
                thickness=border_w, lineType=cv2.LINE_AA,
            )
        page.paste(PILImage.fromarray(arr).convert(page.mode))

        if count == 4:
            draw = ImageDraw.Draw(page)
            font_lbl = _named_font("Barlow-Regular.ttf", int(36 * SCALE))
            font_sub = _named_font("Barlow-Regular.ttf", int(24 * SCALE))
            ne_poly = _rot_poly(golf_base_poly, cx_pt, cy_pt, 315.0)
            ne_cx = sum(p[0] for p in ne_poly) / 4.0
            ne_cy = sum(p[1] for p in ne_poly) / 4.0
            p0 = _pt_xy(ne_cx, ne_cy)
            p_end = _pt_xy(2045.0, ne_cy)
            stroke = max(2, int(round(1.4 * SCALE)))
            rad_px = max(5, int(round(5.0 * SCALE)))
            draw.line([p0, p_end], fill=NAVY + (255,), width=stroke)
            draw.ellipse(
                (p0[0] - rad_px, p0[1] - rad_px, p0[0] + rad_px, p0[1] + rad_px),
                fill=NAVY + (255,),
            )
            draw.text(_pt_xy(2045.0, ne_cy - 30.0), "Logo", font=font_lbl, fill=NAVY + (255,), anchor="rm")
            draw.text(_pt_xy(2045.0, ne_cy + 26.0), "(4 Panels)", font=font_sub, fill=(105, 108, 118, 255), anchor="rm")

    def _render_umbrella_sleeve_page(
        self,
        page: PILImage.Image,
        spec: dict,
        product_key: str,
        job: JobSpec,
        mark: PILImage.Image | None,
    ) -> None:
        """Render Paula-standard Page 2 Sleeve Design spec sheet for stick/compact umbrellas."""
        import numpy as np

        pspec = product_specs().get(product_key) or {}
        sleeve_cfg = dict(pspec.get("sleeve") or {})
        top_margin_cm = float(sleeve_cfg.get("top_margin_cm") or 6.5)
        max_len_cm = float(sleeve_cfg.get("max_length_cm") or sleeve_cfg.get("logo_height_cm") or 9.0)
        max_w_cm = float(sleeve_cfg.get("max_width_cm") or 4.0)
        sleeve_len_cm = float(sleeve_cfg.get("sleeve_length_cm") or 28.0)
        sleeve_w_cm = float(sleeve_cfg.get("sleeve_width_cm") or 7.0)
        handle_style = str(sleeve_cfg.get("handle_style") or "travel")

        # Keep official Weatherman top header strip + navy bar (0..330pt) and legal
        # footer (3178..3260pt); clear the entire middle body cleanly to pure white.
        self._fill_cover(page, (0.0, 330.0, 2126.0, 2848.0), (255, 255, 255))

        # Stamp unified Weatherman header with "Canopy & Sleeve" subtitle & Panels:.
        sleeve_spec = dict(spec)
        self._stamp_header(page, sleeve_spec, job, product_key=product_key)
        # Override subtitle line cleanly to "Canopy & Sleeve" (matches Paula f_04_15).
        header_bg = self._sample_header_bg(page)
        draw = ImageDraw.Draw(page)
        sub_box = (spec.get("product_identity") or {}).get("subtitle")
        if sub_box:
            sx, sy, sw, sh = _pts(sub_box)
            draw.rectangle((sx - 4, sy - 2, sx + sw + 8, sy + sh + 4), fill=header_bg + (255,))
            font_sub_hdr = _named_font("Barlow-Regular.ttf", int(44.5 * SCALE))
            draw.text(
                (sx, sy + sh * 0.82),
                "Canopy & Sleeve",
                font=font_sub_hdr,
                fill=NAVY + (255,),
                anchor="ls",
            )

        navy_rgba = NAVY + (255,)
        slate_rgba = (96, 100, 112, 255)
        light_border = (176, 180, 188, 255)
        fabric = job.fabric_rgb

        # Left column: Sleeve Design heading + Color Swatches.
        font_h1 = _named_font("Lexend-SemiBold.ttf", int(58 * SCALE))
        font_h2 = _named_font("Barlow-Regular.ttf", int(34 * SCALE))
        font_sec = _named_font("Lexend-SemiBold.ttf", int(34 * SCALE))
        draw.text(_pt_xy(100.0, 385.0), "Sleeve Design", font=font_h1, fill=navy_rgba, anchor="lm")
        draw.text(_pt_xy(100.0, 448.0), "Dimension and Placement", font=font_h2, fill=slate_rgba, anchor="lm")

        draw.text(_pt_xy(100.0, 595.0), "Fabric/Pattern Colors", font=font_sec, fill=navy_rgba, anchor="lm")
        draw.text(_pt_xy(100.0, 748.0), "Logo/Graphic Colors", font=font_sec, fill=navy_rgba, anchor="lm")
        self._stamp_colors(page, sleeve_spec, job)

        # Center column: Proportional 1:1 vertical Sleeve Drawing with authentic handle.
        cx = 1090.0
        y_cuff = 860.0
        max_body_h = 2040.0
        max_body_w = 340.0
        pt_per_cm = min(max_body_h / max(sleeve_len_cm, 10.0), max_body_w / max(sleeve_w_cm, 4.0))
        body_h = sleeve_len_cm * pt_per_cm
        top_w = sleeve_w_cm * pt_per_cm
        bot_w = top_w * (0.78 if handle_style == "stick" else 0.90)
        y_bot = y_cuff + body_h

        # 1. Handle above cuff (permanent matte black photographic silhouette).
        handle_col = (24, 24, 26, 255)
        handle_hi = (52, 54, 58, 255)
        if handle_style == "curved":
            # Trek ergonomic curved handle.
            h_pts = [
                _pt_xy(cx - top_w * 0.28, y_cuff),
                _pt_xy(cx - top_w * 0.26, y_cuff - 155.0),
                _pt_xy(cx - top_w * 0.42, y_cuff - 290.0),
                _pt_xy(cx - top_w * 0.34, y_cuff - 355.0),
                _pt_xy(cx + top_w * 0.10, y_cuff - 365.0),
                _pt_xy(cx + top_w * 0.32, y_cuff - 310.0),
                _pt_xy(cx + top_w * 0.28, y_cuff - 140.0),
                _pt_xy(cx + top_w * 0.26, y_cuff),
            ]
            draw.polygon(h_pts, fill=handle_col)
        elif handle_style == "stick":
            # Walk / Kids classic straight stick handle.
            hw_top = top_w * 0.30
            hw_bot = top_w * 0.24
            h_len = 370.0
            h_pts = [
                _pt_xy(cx - hw_bot, y_cuff),
                _pt_xy(cx - hw_top, y_cuff - h_len + 30.0),
                _pt_xy(cx - hw_top * 0.85, y_cuff - h_len),
                _pt_xy(cx + hw_top * 0.85, y_cuff - h_len),
                _pt_xy(cx + hw_top, y_cuff - h_len + 30.0),
                _pt_xy(cx + hw_bot, y_cuff),
            ]
            draw.polygon(h_pts, fill=handle_col)
            draw.line(
                [_pt_xy(cx - hw_top * 0.35, y_cuff - 20.0), _pt_xy(cx - hw_top * 0.35, y_cuff - h_len + 40.0)],
                fill=handle_hi,
                width=max(3, int(round(3.0 * SCALE))),
            )
        else:
            # Travel / Collapsible rounded compact grip.
            hw = top_w * 0.32
            h_len = 290.0
            draw.rounded_rectangle(
                (*_pt_xy(cx - hw, y_cuff - h_len), *_pt_xy(cx + hw, y_cuff + 16.0)),
                radius=int(round(hw * 0.65 * SCALE)),
                fill=handle_col,
            )

        # 2. Sleeve fabric body polygon (tapered bottom end).
        taper_y = y_bot - min(85.0, body_h * 0.08)
        sleeve_poly = [
            _pt_xy(cx - top_w * 0.5, y_cuff),
            _pt_xy(cx + top_w * 0.5, y_cuff),
            _pt_xy(cx + top_w * 0.5, taper_y),
            _pt_xy(cx + bot_w * 0.5, y_bot),
            _pt_xy(cx - bot_w * 0.5, y_bot),
            _pt_xy(cx - top_w * 0.5, taper_y),
        ]
        draw.polygon(sleeve_poly, fill=fabric + (255,))
        stroke_body = max(2, int(round(1.6 * SCALE)))
        border_col = light_border if min(fabric) > 195 else (68, 72, 80, 255)
        draw.line(sleeve_poly + [sleeve_poly[0]], fill=border_col, width=stroke_body)

        # 3. Reflective silver cuff band at top of sleeve + dashed seam line.
        cuff_h = max(18.0, 0.85 * pt_per_cm)
        draw.rectangle(
            (*_pt_xy(cx - top_w * 0.5, y_cuff), *_pt_xy(cx + top_w * 0.5, y_cuff + cuff_h)),
            fill=(198, 200, 206, 255),
            outline=(152, 155, 162, 255),
            width=max(2, int(round(1.0 * SCALE))),
        )
        seam_y = y_cuff + min(top_margin_cm * 0.55, 3.8) * pt_per_cm
        dash_col = (145, 148, 156, 255) if min(fabric) > 150 else (180, 184, 192, 255)
        x_l = cx - top_w * 0.48
        x_r = cx + top_w * 0.48
        seg = 12.0
        cur_x = x_l
        while cur_x < x_r:
            draw.line(
                [_pt_xy(cur_x, seam_y), _pt_xy(min(cur_x + seg, x_r), seam_y)],
                fill=dash_col,
                width=max(2, int(round(1.2 * SCALE))),
            )
            cur_x += seg * 2.0

        # 4. Stamp client logo vertically (90° CCW, matching Paula sleeve specs).
        logo_y0 = y_cuff + top_margin_cm * pt_per_cm
        stamped_len_cm = max_len_cm
        stamped_w_cm = max_w_cm
        logo_y1 = logo_y0 + max_len_cm * pt_per_cm

        if mark is not None:
            art = _trim_mark(_strip_mark_backdrop(mark))
            if art.width > 0 and art.height > 0:
                # Rotate 90° CCW so horizontal wordmarks run vertically along sleeve.
                rot_art = art.rotate(90, expand=True, resample=PILImage.Resampling.BICUBIC)
                rot_art = _trim_mark(rot_art)
                # Fit strictly inside (max_w_cm × max_len_cm) preserving aspect ratio.
                scale_cm = min(max_w_cm / rot_art.width, max_len_cm / rot_art.height)
                stamped_w_cm = max(0.5, rot_art.width * scale_cm)
                stamped_len_cm = max(0.5, rot_art.height * scale_cm)
                target_px_w = max(8, int(round(stamped_w_cm * pt_per_cm * SCALE)))
                target_px_h = max(8, int(round(stamped_len_cm * pt_per_cm * SCALE)))
                fitted = self._fit_logo_exact(rot_art, target_px_w, target_px_h, crisp_threshold=128)
                # Contrast halo if ink closely matches fabric luminance.
                arr_art = np.array(fitted)
                a_mask = arr_art[:, :, 3] > 60
                if a_mask.any():
                    ink_rgb = arr_art[a_mask, :3].mean(axis=0)
                    ink_lum = 0.2126 * float(ink_rgb[0]) + 0.7152 * float(ink_rgb[1]) + 0.0722 * float(ink_rgb[2])
                    bg_lum = 0.2126 * fabric[0] + 0.7152 * fabric[1] + 0.0722 * fabric[2]
                    if abs(ink_lum - bg_lum) < 42.0:
                        halo = (255, 255, 255) if ink_lum < 128.0 else (120, 120, 120)
                        fitted = _outline_mark(fitted, halo, max(1, int(round(1.0 * SCALE))), fill=True)
                px = int(round(cx * SCALE - fitted.width / 2.0))
                py = int(round(logo_y0 * SCALE))
                page.paste(fitted, (px, py), fitted)
                logo_y1 = (py + fitted.height) / SCALE

        # 5. Crisp navy dimension arrows on the right of the sleeve.
        font_dim = _named_font("Barlow-Regular.ttf", int(30 * SCALE))
        font_sub = _named_font("Barlow-Regular.ttf", int(23 * SCALE))
        ax = cx + top_w * 0.5 + 62.0
        # Extension hairlines from cuff, logo top, logo bottom.
        ext_col = (180, 184, 194, 255)
        ext_w = max(2, int(round(1.0 * SCALE)))
        for ey in (y_cuff, logo_y0, logo_y1):
            draw.line([_pt_xy(cx + top_w * 0.5 + 10.0, ey), _pt_xy(ax + 12.0, ey)], fill=ext_col, width=ext_w)

        self._draw_hairline_arrow(draw, ax, y_cuff, ax, logo_y0, color=navy_rgba)
        self._draw_hairline_arrow(draw, ax, logo_y0, ax, logo_y1, color=navy_rgba)

        self._paste_rotated_label(
            page,
            (ax + 10.0, (y_cuff + logo_y0) * 0.5 - 85.0, 50.0, 170.0),
            self._fmt_cm(top_margin_cm),
            font_dim,
            navy_rgba,
            angle=90.0,
            wipe=False,
        )
        self._paste_rotated_label(
            page,
            (ax + 10.0, (logo_y0 + logo_y1) * 0.5 - 95.0, 50.0, 190.0),
            self._fmt_cm(stamped_len_cm),
            font_dim,
            navy_rgba,
            angle=90.0,
            wipe=False,
        )
        self._paste_rotated_label(
            page,
            (ax + 58.0, (logo_y0 + logo_y1) * 0.5 - 120.0, 40.0, 240.0),
            "(artwork length)",
            font_sub,
            slate_rgba,
            angle=90.0,
            wipe=False,
        )

        # Bottom caption showing exact printed sleeve artwork footprint.
        draw.text(
            _pt_xy(cx, y_bot + 54.0),
            f"Sleeve artwork: {self._fmt_cm(stamped_len_cm)} × {self._fmt_cm(stamped_w_cm)}  (max {self._fmt_cm(max_len_cm)} × {self._fmt_cm(max_w_cm)})",
            font=font_sub,
            fill=slate_rgba,
            anchor="mm",
        )

        # Right column: Paula's IMPORTANT INFORMATION block (f_04_15 / f_13_40).
        imp_x = 1480.0
        font_imp_hdr = _named_font("Lexend-SemiBold.ttf", int(36 * SCALE))
        font_imp_body = _named_font("Barlow-Regular.ttf", int(28 * SCALE))
        draw.text(_pt_xy(imp_x, 595.0), "IMPORTANT", font=font_imp_hdr, fill=navy_rgba, anchor="lm")
        draw.text(_pt_xy(imp_x, 642.0), "INFORMATION:", font=font_imp_hdr, fill=navy_rgba, anchor="lm")
        draw.line(
            [_pt_xy(imp_x, 670.0), _pt_xy(imp_x + 310.0, 670.0)],
            fill=navy_rgba,
            width=max(2, int(round(2.0 * SCALE))),
        )
        bullets = (
            "• Dimensions are in CM",
            "• Scale 1:1",
            "• Print the client logo",
            "  exactly like the graphic",
            "• Please follow mock-up",
            "  instructions",
            "• Optional sleeve add-on",
        )
        for i_b, btxt in enumerate(bullets):
            draw.text(
                _pt_xy(imp_x, 725.0 + i_b * 46.0),
                btxt,
                font=font_imp_body,
                fill=slate_rgba,
                anchor="lm",
            )

    def _blank_photo_logo_zone(

        self,
        page: PILImage.Image,
        cover: tuple[float, float, float, float],
        fabric: tuple[int, int, int],
    ) -> None:
        """Wipe baked sample marks on the Black front photo using local fabric color.

        ``backpack_front_base.png`` still contains the M13 sample; pale inpaint alone
        leaves ghosts. Fill the logo cover with the median dark-fabric rim color so
        only the client mark is stamped afterward.
        """
        import cv2
        import numpy as np

        x, y, w, h = _pts(cover)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(page.width, x + w), min(page.height, y + h)
        if x1 - x0 < 12 or y1 - y0 < 12:
            return
        crop = np.array(page.crop((x0, y0, x1, y1)).convert("RGB"))
        hh, ww = crop.shape[:2]
        lum = crop.mean(axis=2).astype(np.float32)
        chroma = crop.max(axis=2) - crop.min(axis=2)
        # Pale / near-white sample glyphs on black fabric.
        pale = ((lum > 95) & (chroma < 55)) | ((lum > 140) & (chroma < 80))
        mask = pale.astype(np.uint8) * 255
        if int(mask.max()) == 0:
            # Fallback: blank whole cover with dark rim fabric.
            band = max(4, min(hh, ww) // 12)
            rim = np.zeros((hh, ww), dtype=bool)
            rim[:band, :] = True
            rim[-band:, :] = True
            rim[:, :band] = True
            rim[:, -band:] = True
            dark = rim & (lum < 90)
            local = (
                np.median(crop[dark], axis=0).astype(np.uint8)
                if int(dark.sum()) >= 16
                else np.array(fabric, dtype=np.uint8)
            )
            crop[:, :] = local
            page.paste(PILImage.fromarray(crop), (x0, y0))
            return

        mask = cv2.dilate(mask, np.ones((7, 7), np.uint8), iterations=3)
        # Heal with surrounding fabric so the plate does not read as a flat patch.
        bgr = cv2.cvtColor(crop, cv2.COLOR_RGB2BGR)
        healed = cv2.inpaint(bgr, mask, 7, cv2.INPAINT_TELEA)
        crop = cv2.cvtColor(healed, cv2.COLOR_BGR2RGB)
        # Second pass: any leftover pale crumbs → local dark fabric.
        lum2 = crop.mean(axis=2)
        chroma2 = crop.max(axis=2) - crop.min(axis=2)
        leftover = (lum2 > 110) & (chroma2 < 60)
        if leftover.any():
            dark_px = crop[(lum2 < 85) & (~leftover)]
            local = (
                np.median(dark_px, axis=0).astype(np.uint8)
                if len(dark_px) >= 16
                else np.array(fabric, dtype=np.uint8)
            )
            crop[leftover] = local
        page.paste(PILImage.fromarray(crop), (x0, y0))

    def _clear_lineart_logo_zone(
        self,
        page: PILImage.Image,
        cover: tuple[float, float, float, float],
        fabric: tuple[int, int, int],
        box: tuple[float, float, float, float] | None = None,
        *,
        fill_stamp: bool = True,
    ) -> None:
        """Remove the baked sample mark on Graphic Sample Option #1 line art.

        Flat line-art fill already paints the bag to fabric RGB, so filling the
        placement art bound with the same fabric is continuous (no plate). Any
        remaining bright/white glyph pixels from the sample mark are healed
        cleanly without contaminating surrounding ink lines or zipper pulls.
        """
        import cv2
        import numpy as np

        x, y, w, h = _pts(cover)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(page.width, x + w), min(page.height, y + h)
        if x1 - x0 < 12 or y1 - y0 < 12:
            return
        crop = np.array(page.crop((x0, y0, x1, y1)).convert("RGB"))
        fabric_lum = float(np.mean(fabric))
        lum = crop.mean(axis=2).astype(np.float32)

        # Only target bright glyph pixels significantly brighter than fabric background
        pale = lum > max(185.0, fabric_lum + 40.0)
        mask = (pale.astype(np.uint8) * 255)
        if int(mask.max()) > 0:
            mask = cv2.dilate(mask, np.ones((5, 5), np.uint8), iterations=1)
            bgr = cv2.cvtColor(crop, cv2.COLOR_RGB2BGR)
            healed = cv2.inpaint(bgr, mask, 3, cv2.INPAINT_TELEA)
            crop = cv2.cvtColor(healed, cv2.COLOR_BGR2RGB)
            page.paste(PILImage.fromarray(crop), (x0, y0))

        if fill_stamp:
            art_box = box or cover
            self._fill_cover(page, art_box, fabric)

    def _paint_artwork_swatch(
        self,
        page: PILImage.Image,
        template: PILImage.Image,
        slot: dict,
        fabric: tuple[int, int, int],
        *,
        job: JobSpec | None = None,
    ) -> None:
        """Artwork callout: active fabric plate (matches sun shirt / product body)."""
        cover = slot.get("cover") or slot.get("box")
        if not cover:
            return
        x, y, w, h = _pts(cover)
        if w < 1 or h < 1:
            return
        bg_rgb = tuple(int(v) for v in (job.fabric_rgb if job is not None else fabric))
        border_rgb = shade_color(bg_rgb, 0.88)
        swatch = self.renderer.solid_artwork_panel((w, h), bg_rgb=bg_rgb, border_rgb=border_rgb)
        if page.mode == "RGBA":
            page.paste(swatch, (x, y), swatch)
        else:
            page.paste(swatch.convert("RGB"), (x, y))

    def _clear_schematic_fill(
        self,
        page: PILImage.Image,
        cover: tuple[float, float, float, float],
        fill: tuple[int, int, int] = (255, 255, 255),
    ) -> None:
        """Recolor the top-view company-logo gore (gray placeholder) to a contrast fill."""
        import cv2
        import numpy as np

        x, y, w, h = _pts(cover)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(page.width, x + w), min(page.height, y + h)
        if x1 - x0 < 8 or y1 - y0 < 8:
            return
        crop = np.array(page.crop((x0, y0, x1, y1)))
        rgb = crop[:, :, :3]
        lum = rgb.mean(axis=2)
        chroma = rgb.max(axis=2) - rgb.min(axis=2)
        # Mid-grey plates only — exclude navy seam line-art (lum < ~150).
        placeholder = (chroma < 42) & (lum > 150) & (lum < 242)
        blob = cv2.erode(placeholder.astype(np.uint8) * 255, np.ones((3, 3), np.uint8), iterations=1)
        blob = cv2.dilate(blob, np.ones((5, 5), np.uint8), iterations=3)
        rgb[blob > 0] = np.array(fill, dtype=np.uint8)
        crop[:, :, :3] = rgb
        page.paste(PILImage.fromarray(crop), (x0, y0))

    @staticmethod
    def _draw_cmyk_swatch_pil(
        draw: ImageDraw.ImageDraw,
        box: tuple[float, float, float, float],
    ) -> None:
        """Draw Paula's 4-triangle CMYK Full Color Print icon inside ``box`` (PDF pts)."""
        lx, ly, lw, lh = _pts(box)
        # Clear swatch region to pure white first.
        draw.rectangle((lx - 2, ly - 2, lx + lw + 2, ly + lh + 2), fill=(255, 255, 255, 255))
        # Crisp square icon matching Paula's Illustrator CMYK mark (f_10_46).
        size = min(lw, int(round(lh * 1.15)))
        sx = lx
        sy = ly + (lh - size) // 2
        tl = (sx, sy)
        tr = (sx + size, sy)
        br = (sx + size, sy + size)
        bl = (sx, sy + size)
        mid = (sx + size // 2, sy + size // 2)
        draw.polygon([tl, mid, bl], fill=(0, 174, 239, 255))     # Cyan (left)
        draw.polygon([tl, tr, mid], fill=(236, 0, 140, 255))     # Magenta (top)
        draw.polygon([tr, br, mid], fill=(255, 242, 0, 255))     # Yellow (right)
        draw.polygon([bl, mid, br], fill=(0, 0, 0, 255))         # Black (bottom)
        draw.rectangle(
            (sx, sy, sx + size, sy + size),
            outline=(165, 168, 175, 255),
            width=max(2, int(round(1.0 * SCALE))),
        )

    def _stamp_colors(self, page: PILImage.Image, spec: dict, job: JobSpec) -> None:
        colors = spec.get("colors")
        if not colors:
            return
        draw = ImageDraw.Draw(page)
        fabric = job.fabric_rgb
        logo_rgb = logo_color_rgb(job.logo_color_name)
        outline = (150, 152, 158, 255)
        stroke = max(2, int(round(1.4 * SCALE)))

        sx, sy, sw, sh = _pts(colors["fabric_swatch"])
        draw.rectangle((sx, sy, sx + sw, sy + sh), fill=fabric + (255,))
        if max(fabric) > 210:
            draw.rectangle((sx, sy, sx + sw, sy + sh), outline=outline, width=stroke)

        if is_full_color_logo(job.logo_color_name):
            self._draw_cmyk_swatch_pil(draw, colors["logo_swatch"])
        else:
            lx, ly, lw, lh = _pts(colors["logo_swatch"])
            draw.rectangle((lx, ly, lx + lw, ly + lh), fill=logo_rgb + (255,))
            if max(logo_rgb) > 210:
                draw.rectangle((lx, ly, lx + lw, ly + lh), outline=outline, width=stroke)

        bold = bool(colors.get("font_bold", False))
        font_pt = int(colors.get("font_pt", 14))
        font_name = str(colors.get("font") or "").strip()
        if font_name:
            font = _named_font(font_name, int(font_pt * SCALE))
        else:
            font = _font(bold, int(font_pt * SCALE))
        logo_text = logo_sheet_label(job.logo_color_name)
        if bool(colors.get("font_bold")) or font_pt >= 24:
            self._stamp_label(draw, colors["fabric_label"], [fabric_sheet_label(job.fabric_name)], font)
            self._stamp_label(draw, colors["logo_label"], [logo_text], font)
        else:
            self._stamp_label(draw, colors["fabric_label"], fabric_sheet_lines(job.fabric_name), font)
            self._stamp_label(draw, colors["logo_label"], [logo_text], font)

    def _stamp_label(
        self,
        draw: ImageDraw.ImageDraw,
        box: tuple[float, float, float, float],
        lines: list[str],
        font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    ) -> None:
        x, y, w, h = _pts(box)
        draw.rectangle((x, y, x + w, y + h), fill=(255, 255, 255, 255))
        lines = [ln for ln in lines if ln]
        if not lines:
            return
        fill = NAVY + (255,)
        pad_x = int(10 * SCALE)
        if len(lines) == 1:
            draw.text((x + pad_x, y + h * 0.5), lines[0], font=font, fill=fill, anchor="lm")
            return
        gap = max(2, int(2 * SCALE))
        sizes = [draw.textbbox((0, 0), ln, font=font) for ln in lines]
        heights = [b[3] - b[1] for b in sizes]
        total = sum(heights) + gap * (len(lines) - 1)
        cy = y + max(0, (h - total) // 2)
        for ln, bh in zip(lines, heights):
            draw.text((x, cy), ln, font=font, fill=fill)
            cy += bh + gap

    @staticmethod
    def _sample_header_bg(page: PILImage.Image) -> tuple[int, int, int]:
        """Sample the exact off-white header strip RGB from the template page."""
        px = min(page.width - 1, int(round(850 * SCALE)))
        py = min(page.height - 1, int(round(24 * SCALE)))
        r, g, b = page.convert("RGB").getpixel((px, py))
        if r > 220 and g > 220 and b > 220 and max(r, g, b) - min(r, g, b) < 16:
            return (int(r), int(g), int(b))
        return HEADER_BG

    def _stamp_header(
        self,
        page: PILImage.Image,
        spec: dict,
        job: JobSpec,
        *,
        product_key: str | None = None,
    ) -> None:
        draw = ImageDraw.Draw(page)
        header_bg = self._sample_header_bg(page)

        # Clear the baked navy chip AND the top-right PRODUCTION WORKSHEET badge
        # FIRST so widened metadata values never collide and no sheet numbers remain.
        chip_box = spec.get("chip")
        if chip_box:
            cx, cy, cw, ch = _pts(chip_box)
            draw.rectangle(
                (cx - 2, cy - 2, cx + cw + 2, cy + ch + 2),
                fill=header_bg + (255,),
            )
        bx, by, bw, bh = _pts(_PAULA_WORKSHEET_BADGE)
        draw.rectangle((bx, by, bx + bw, by + bh), fill=header_bg + (255,))

        # On umbrella worksheets, replace "Last Update:" with "Panels:" per Paula
        # so Peerless/factory immediately see panel count in the header.
        use_panels_row = (
            self._job_family(job) == "umbrella"
            and bool(spec.get("panels_label_box"))
        )
        if use_panels_row:
            px, py, pw, ph = _pts(spec["panels_label_box"])
            draw.rectangle((px, py, px + pw, py + ph), fill=header_bg + (255,))
            label_x = float(spec.get("panels_label_x") or 838.0)
            font_label = _named_font("Barlow-SemiBold.ttf", int(40 * SCALE))
            draw.text(
                _pt_xy(label_x, 124.3),
                "Panels:",
                font=font_label,
                fill=NAVY + (255,),
                anchor="ls",
            )

        fields = spec.get("header_fields") or {}
        if fields:
            font_meta = _named_font("Barlow-Regular.ttf", int(33 * SCALE))
            values = {
                "request_date": job.request_date or "—",
                "last_update": (
                    (job.panel_config or "Standard 1 Panel")
                    if use_panels_row
                    else (job.last_update or "—")
                ),
                "project_owner": job.project_owner or "—",
                "print_order": job.print_order or "—",
            }
            # Wipe all field boxes cleanly with header_bg first, then render text
            # so neighboring rows never clip descenders.
            for key, box in fields.items():
                x, y, w, h = _pts(box)
                draw.rectangle(
                    (x - int(3 * SCALE), y - int(2 * SCALE), x + w + int(6 * SCALE), y + h + int(2 * SCALE)),
                    fill=header_bg + (255,),
                )
            for key, box in fields.items():
                text = str(values.get(key) or "—")
                if text in {"", "—"} and key == "print_order":
                    text = "—"
                x, y, w, h = _pts(box)
                draw.text((x + int(4 * SCALE), y + h * 0.5), text, font=font_meta, fill=NAVY + (255,), anchor="lm")

        self._stamp_product_identity(
            page, spec, job, header_bg=header_bg, product_key=product_key
        )

    def _stamp_product_identity(
        self,
        page: PILImage.Image,
        spec: dict,
        job: JobSpec,
        *,
        header_bg: tuple[int, int, int] | None = None,
        product_key: str | None = None,
    ) -> None:
        """Rewrite baked Walk title / subtitle / style # for the selected stick style."""
        boxes = spec.get("product_identity")
        if not boxes:
            return
        if not product_key:
            product_key = next(
                (
                    key
                    for key in job.product_keys
                    if 1 in STYLE_PAGES.get(key, []) and style_family(key) == "umbrella"
                ),
                None,
            )
        if not product_key:
            return
        pspec = product_specs().get(product_key) or {}
        title = str(pspec.get("display_name") or product_key).strip()
        subtitle = str(pspec.get("subtitle") or "").strip()
        style_no = str(pspec.get("style_number") or "").strip()
        style_line = f"Style #: {style_no}" if style_no else "Style #:"

        bg = header_bg or self._sample_header_bg(page)
        draw = ImageDraw.Draw(page)
        wipe_box = boxes.get("wipe_box")
        if wipe_box:
            wx, wy, ww, wh = _pts(wipe_box)
            draw.rectangle((wx, wy, wx + ww, wy + wh), fill=bg + (255,))

        entries = (
            (
                "title",
                title,
                float(boxes.get("title_pt") or 63.0),
                str(boxes.get("title_font") or "Lexend-SemiBold.ttf"),
            ),
            (
                "subtitle",
                subtitle,
                float(boxes.get("subtitle_pt") or 44.5),
                str(boxes.get("subtitle_font") or "Barlow-Regular.ttf"),
            ),
            (
                "style",
                style_line,
                float(boxes.get("style_pt") or 44.5),
                str(boxes.get("style_font") or "Barlow-Regular.ttf"),
            ),
        )
        # If no unified wipe_box was configured, wipe all boxes first so later rows
        # never slice descenders (e.g. 'y' in "Double Canopy Umbrella").
        if not wipe_box:
            for field, text, _pt, _fn in entries:
                box = boxes.get(field)
                if not box or not text:
                    continue
                x, y, w, h = _pts(box)
                draw.rectangle(
                    (
                        x - int(4 * SCALE),
                        y - int(2 * SCALE),
                        x + w + int(8 * SCALE),
                        y + h + int(3 * SCALE),
                    ),
                    fill=bg + (255,),
                )
        for field, text, pt, font_name in entries:
            box = boxes.get(field)
            if not box or not text:
                continue
            x, y, w, h = _pts(box)
            font = _named_font(font_name, int(pt * SCALE))
            draw.text(
                (x, y + h * 0.82),
                text,
                font=font,
                fill=NAVY + (255,),
                anchor="ls",
            )

    @staticmethod
    def _fit_logo_exact(
        logo: PILImage.Image,
        max_w: int,
        max_h: int,
        *,
        crisp_threshold: int = 128,
    ) -> PILImage.Image:
        """Uniformly scale logo (both up and down) to fit ``(max_w, max_h)``
        while preserving exact aspect ratio — never distorts, never caps small
        uploads below their true physical cm size."""
        import numpy as np

        img = logo.convert("RGBA")
        if img.width < 1 or img.height < 1:
            return img
        mw = max(1, int(max_w))
        mh = max(1, int(max_h))
        scale = min(mw / img.width, mh / img.height)
        nw = max(1, int(round(img.width * scale)))
        nh = max(1, int(round(img.height * scale)))
        if nh > mh:
            nh = mh
            nw = max(1, int(round(nh * img.width / img.height)))
        if nw > mw:
            nw = mw
            nh = max(1, int(round(nw * img.height / img.width)))
        out = img.resize((nw, nh), PILImage.Resampling.LANCZOS)
        if crisp_threshold > 0:
            arr = np.array(out)
            alpha = arr[:, :, 3]
            arr[:, :, 3] = np.where(alpha >= int(crisp_threshold), 255, 0).astype(np.uint8)
            out = PILImage.fromarray(arr, "RGBA")
        return out

    def _load_umbrella_studio(self, asset_name: str) -> tuple[PILImage.Image, PILImage.Image] | None:
        cache = getattr(self, "_studio_cache", None)
        if cache is None:
            cache = {}
            self._studio_cache = cache
        if asset_name not in cache:
            base_path = UMBRELLA_STUDIO_DIR / f"{asset_name}_base.png"
            mask_path = UMBRELLA_STUDIO_DIR / f"{asset_name}_mask.png"
            if not base_path.exists() or not mask_path.exists():
                return None
            cache[asset_name] = (
                PILImage.open(base_path).convert("RGB"),
                PILImage.open(mask_path).convert("L"),
            )
        return cache[asset_name]

    def _render_umbrella_front_studio(
        self,
        page: PILImage.Image,
        product_key: str,
        job: JobSpec,
        mark: PILImage.Image | None,
    ) -> None:
        """Render authentic per-model studio Front View + Sleeve onto Page 1.

        Uses the matching Shopify White/Black studio asset pair so the handle,
        shaft, finial tip, button, wrist loop, and reflective trim ALWAYS stay
        true photographic black/silver regardless of fabric color.
        """
        import numpy as np

        cfg = UMBRELLA_STUDIO_SPECS.get(product_key) or UMBRELLA_STUDIO_SPECS["walk"]
        loaded = self._load_umbrella_studio(str(cfg["asset"]))
        if loaded is None:
            return
        base_img, mask_img = loaded
        b_arr = np.array(base_img, dtype=np.float32)
        m_arr = (np.array(mask_img, dtype=np.float32) / 255.0)[..., None]

        fabric = job.fabric_rgb
        lum = 0.2126 * b_arr[:, :, 0] + 0.7152 * b_arr[:, :, 1] + 0.0722 * b_arr[:, :, 2]
        fab_lums = lum[m_arr[:, :, 0] > 0.8]
        p95 = float(np.percentile(fab_lums, 95)) if fab_lums.size else 245.0
        mean_sh = float(np.median(fab_lums) / max(p95, 1.0)) if fab_lums.size else 0.94
        shading = np.clip(lum / max(p95, 1.0), 0.0, 1.08)[..., None]

        target = np.array(fabric, dtype=np.float32).reshape(1, 1, 3)
        if min(fabric) > 225:
            # White canopy: keep pristine white studio lighting directly.
            recolored = b_arr
        elif max(fabric) < 90:
            # Dark fabrics (Black / Charcoal / Deep Navy): preserve crease & vent
            # contrast so double-canopy vents and rib lines stay razor-sharp.
            recolored = target * (0.45 + 0.65 * shading) + np.clip(
                (shading - mean_sh) * 90.0, -20.0, 35.0
            )
        else:
            recolored = target * (0.12 + 0.90 * shading)

        comp = np.clip(
            b_arr * (1.0 - m_arr) + np.clip(recolored, 0.0, 255.0) * m_arr,
            0.0,
            255.0,
        ).astype(np.uint8)
        studio = PILImage.fromarray(comp, "RGB").convert("RGBA")

        if mark is not None and mark.width > 0 and mark.height > 0:
            art = _strip_mark_backdrop(_trim_mark(mark.convert("RGBA")))
            if art.width > 0 and art.height > 0 and art.getchannel("A").getextrema()[1] > 0:
                # Auto contrast safeguard only if ink and fabric collide in luminance.
                arr_art = np.array(art)
                a_mask = arr_art[:, :, 3] > 60
                outline = None
                if a_mask.any():
                    ink_rgb = arr_art[a_mask, :3].mean(axis=0)
                    ink_lum = 0.2126 * float(ink_rgb[0]) + 0.7152 * float(ink_rgb[1]) + 0.0722 * float(ink_rgb[2])
                    bg_lum = 0.2126 * fabric[0] + 0.7152 * fabric[1] + 0.0722 * fabric[2]
                    if abs(ink_lum - bg_lum) < 42.0:
                        outline = (255, 255, 255) if ink_lum < 128.0 else (120, 120, 120)

                printable = umbrella_panel_printable(product_key)
                stamp_w_cm, stamp_h_cm, _ = resolve_umbrella_logo_fit(
                    float(art.width),
                    float(art.height),
                    max_width_cm=printable["max_width_cm"],
                    zone_height_cm=printable["zone_height_cm"],
                    ideal_height_cm=printable["ideal_height_cm"],
                    mode=str(getattr(job, "logo_fit_mode", None) or "auto"),
                )
                px_per_cm = float(cfg["canopy_px_per_cm"])
                max_cw, max_ch = cfg["canopy_max_box"]
                cw = min(max_cw, max(16.0, stamp_w_cm * px_per_cm))
                ch = min(max_ch, max(16.0, stamp_h_cm * px_per_cm))
                canopy_art = self._fit_logo_exact(
                    art, int(round(cw)), int(round(ch)), crisp_threshold=128
                )
                if outline:
                    canopy_art = _outline_mark(canopy_art, outline, 2, fill=True)
                ccx, ccy = cfg["canopy_center"]
                studio.alpha_composite(
                    canopy_art,
                    (
                        int(round(ccx - canopy_art.width / 2.0)),
                        int(round(ccy - canopy_art.height / 2.0)),
                    ),
                )

                # Closed sleeve logo — optional add-on (blank sleeve when toggle is off).
                if bool(getattr(job, "include_sleeve", False)):
                    sx, sy, sw, sh = cfg["sleeve_box"]
                    sleeve_art = self._fit_logo_exact(
                        art,
                        max(12, int(round(sw * 0.88))),
                        max(10, int(round(sh * 0.86))),
                        crisp_threshold=128,
                    )
                    if outline:
                        sleeve_art = _outline_mark(sleeve_art, outline, 1, fill=True)
                    studio.alpha_composite(
                        sleeve_art,
                        (
                            int(round(sx + (sw - sleeve_art.width) / 2.0)),
                            int(round(sy + (sh - sleeve_art.height) / 2.0)),
                        ),
                    )

        # Wipe baked Walk Front View + Sleeve cleanly to pure white.
        self._fill_cover(page, UMBRELLA_FRONT_WIPE_BOX, (255, 255, 255))
        dx, dy, dw, dh = _pts(UMBRELLA_FRONT_DEST_BOX)
        fit_ratio = min(dw / studio.width, dh / studio.height)
        nw = max(1, int(round(studio.width * fit_ratio)))
        nh = max(1, int(round(studio.height * fit_ratio)))
        placed = studio.resize((nw, nh), PILImage.Resampling.LANCZOS)
        px = dx + (dw - nw) // 2
        py = dy + (dh - nh) // 2
        page.paste(placed, (px, py), placed)

    def _render_umbrella_panel_sample(
        self,
        page: PILImage.Image,
        product_key: str,
        job: JobSpec,
        mark: PILImage.Image | None,
    ) -> None:
        """Draw Paula's official per-style vector Panel Sample with 1:1 logo scale
        and dynamically aligned factory dimension arrows (Barlow Regular)."""
        import numpy as np

        pspec = product_specs().get(product_key) or {}
        panel = dict(pspec.get("panel") or {})
        if not panel:
            return
        printable = umbrella_panel_printable(product_key)

        height_cm = float(panel.get("height_cm") or 20.5)
        bottom_cm = float(panel.get("bottom_cm") or 42.0)
        top_cm = float(panel.get("top_cm") or (bottom_cm * 0.66))
        ideal_h_cm = float(panel.get("ideal_height_cm") or printable["ideal_height_cm"] or 10.0)
        ideal_bot_cm = float(
            panel.get("ideal_bottom_margin_cm")
            or panel.get("logo_bottom_offset_cm")
            or printable["bottom_margin_cm"]
            or 4.5
        )
        min_bot_cm = float(panel.get("printable_bottom_margin_cm") or ideal_bot_cm)
        has_straps = bool(panel.get("has_elastic_straps", bool(pspec.get("double_canopy"))))
        has_trim = bool(panel.get("has_reflective_trim", True))

        # Clear entire baked Walk Panel Sample + old static callouts to pure white.
        self._fill_cover(page, (120.0, 2005.0, 1940.0, 1130.0), (255, 255, 255))

        # True physical aspect ratio fitted cleanly into the Panel Sample zone.
        max_w_pt = 1220.0
        max_h_pt = 720.0
        pt_per_cm = min(max_w_pt / max(bottom_cm, 1.0), max_h_pt / max(height_cm, 1.0))

        cx = 1063.0
        y_bot = 2960.0
        y_top = y_bot - height_cm * pt_per_cm
        bot_half = (bottom_cm * pt_per_cm) / 2.0
        top_half = (top_cm * pt_per_cm) / 2.0

        tl = (cx - top_half, y_top)
        tr = (cx + top_half, y_top)
        br = (cx + bot_half, y_bot)
        bl = (cx - bot_half, y_bot)

        draw = ImageDraw.Draw(page)
        fabric = job.fabric_rgb

        # 1. Main fabric trapezoid body.
        trap_pts = [_pt_xy(*tl), _pt_xy(*tr), _pt_xy(*br), _pt_xy(*bl)]
        draw.polygon(trap_pts, fill=fabric + (255,))
        if min(fabric) > 205:
            # Crisp neutral perimeter so white/light panels read clearly on white paper.
            border_col = (182, 185, 190, 255)
            draw.line(trap_pts + [trap_pts[0]], fill=border_col, width=max(2, int(round(1.5 * SCALE))))

        # Helper: x along left/right sloped panel edge at any y in [y_top, y_bot].
        def edge_x(y_pt: float) -> tuple[float, float]:
            t = (y_pt - y_top) / max(y_bot - y_top, 1e-6)
            lx = tl[0] + (bl[0] - tl[0]) * t
            rx = tr[0] + (br[0] - tr[0]) * t
            return lx, rx

        # 2. Reflective silver bottom hem trim (Paula factory detail).
        if has_trim:
            trim_h_pt = 0.95 * pt_per_cm
            ty = y_bot - trim_h_pt
            tlx, trx = edge_x(ty)
            trim_poly = [_pt_xy(tlx, ty), _pt_xy(trx, ty), _pt_xy(*br), _pt_xy(*bl)]
            draw.polygon(trim_poly, fill=(198, 200, 204, 255))
            draw.line([_pt_xy(tlx, ty), _pt_xy(trx, ty)], fill=(150, 153, 159, 255), width=max(2, int(round(1.2 * SCALE))))

        # 3. Sloped side elastic straps (double canopy) or crisp side seam strips (single canopy).
        strap_w_pt = (1.35 if has_straps else 0.40) * pt_per_cm
        strap_fill = (112, 114, 118, 255) if has_straps else (130, 132, 136, 255)
        left_strap = [
            _pt_xy(tl[0], y_top),
            _pt_xy(tl[0] + strap_w_pt, y_top),
            _pt_xy(bl[0] + strap_w_pt, y_bot),
            _pt_xy(bl[0], y_bot),
        ]
        right_strap = [
            _pt_xy(tr[0] - strap_w_pt, y_top),
            _pt_xy(tr[0], y_top),
            _pt_xy(br[0], y_bot),
            _pt_xy(br[0] - strap_w_pt, y_bot),
        ]
        draw.polygon(left_strap, fill=strap_fill)
        draw.polygon(right_strap, fill=strap_fill)

        # 4. Compute exact 1:1 physical cm artwork dimensions & vertical placement.
        art_ready: PILImage.Image | None = None
        if mark is not None and mark.width > 0 and mark.height > 0:
            art = _strip_mark_backdrop(_trim_mark(mark.convert("RGBA")))
            if art.width > 0 and art.height > 0 and art.getchannel("A").getextrema()[1] > 0:
                art_ready = art

        if art_ready is not None:
            stamp_w_cm, stamp_h_cm, _ = resolve_umbrella_logo_fit(
                float(art_ready.width),
                float(art_ready.height),
                max_width_cm=printable["max_width_cm"],
                zone_height_cm=printable["zone_height_cm"],
                ideal_height_cm=ideal_h_cm,
                mode=str(getattr(job, "logo_fit_mode", None) or "auto"),
            )
        else:
            stamp_w_cm = float(printable["max_width_cm"])
            stamp_h_cm = ideal_h_cm

        # Match Paula's centering math (e.g. Trek: 10 cm ideal at 5 cm bottom -> center at 10 cm;
        # a 5 cm logo sits at 7.5 cm bottom clearance; a 3.4 cm logo sits at 8.3 cm).
        center_from_bottom_cm = ideal_bot_cm + ideal_h_cm / 2.0
        logo_bottom_cm = max(min_bot_cm, center_from_bottom_cm - stamp_h_cm / 2.0)
        if logo_bottom_cm + stamp_h_cm > height_cm - 1.5:
            logo_bottom_cm = max(min_bot_cm, height_cm - 1.5 - stamp_h_cm)

        logo_w_pt = stamp_w_cm * pt_per_cm
        logo_h_pt = stamp_h_cm * pt_per_cm
        logo_x0 = cx - logo_w_pt / 2.0
        logo_x1 = cx + logo_w_pt / 2.0
        logo_y1 = y_bot - logo_bottom_cm * pt_per_cm
        logo_y0 = logo_y1 - logo_h_pt

        # 5. Stamp the client logo at EXACT 1:1 physical cm scale (zero distortion).
        if art_ready is not None:
            arr_art = np.array(art_ready)
            a_mask = arr_art[:, :, 3] > 60
            outline = None
            if a_mask.any():
                ink_rgb = arr_art[a_mask, :3].mean(axis=0)
                ink_lum = 0.2126 * float(ink_rgb[0]) + 0.7152 * float(ink_rgb[1]) + 0.0722 * float(ink_rgb[2])
                bg_lum = 0.2126 * fabric[0] + 0.7152 * fabric[1] + 0.0722 * fabric[2]
                if abs(ink_lum - bg_lum) < 42.0:
                    outline = (255, 255, 255) if ink_lum < 128.0 else (120, 120, 120)
            target_px_w = max(8, int(round(logo_w_pt * SCALE)))
            target_px_h = max(8, int(round(logo_h_pt * SCALE)))
            fitted = self._fit_logo_exact(
                art_ready, target_px_w, target_px_h, crisp_threshold=128
            )
            if outline:
                fitted = _outline_mark(fitted, outline, max(1, int(round(1.0 * SCALE))), fill=True)
            # Re-measure exact pasted pixel bounds so arrows align edge-to-edge!
            paste_x = int(round(cx * SCALE - fitted.width / 2.0))
            paste_y = int(round(((logo_y0 + logo_y1) * 0.5) * SCALE - fitted.height / 2.0))
            page.paste(fitted, (paste_x, paste_y), fitted)
            logo_x0 = paste_x / SCALE
            logo_x1 = (paste_x + fitted.width) / SCALE
            logo_y0 = paste_y / SCALE
            logo_y1 = (paste_y + fitted.height) / SCALE
            logo_bottom_cm = max(0.0, (y_bot - logo_y1) / pt_per_cm)

        # 6. Draw all four crisp navy factory dimension arrows in Barlow Regular.
        font_dim = _named_font("Barlow-Regular.ttf", int(32 * SCALE))
        font_sub = _named_font("Barlow-Regular.ttf", int(24 * SCALE))
        navy_rgba = NAVY + (255,)
        sub_rgba = (135, 138, 148, 255)

        # (a) Left vertical arrow: panel visible area height.
        left_ax = bl[0] - 58.0
        self._draw_hairline_arrow(draw, left_ax, y_top, left_ax, y_bot, color=navy_rgba)
        self._paste_rotated_label(
            page,
            (left_ax - 62.0, (y_top + y_bot) * 0.5 - 95.0, 52.0, 190.0),
            self._fmt_panel_cm(height_cm),
            font_dim,
            navy_rgba,
            angle=90.0,
            wipe=False,
        )
        self._paste_rotated_label(
            page,
            (left_ax + 10.0, (y_top + y_bot) * 0.5 - 110.0, 40.0, 220.0),
            "(visible area)",
            font_sub,
            sub_rgba,
            angle=90.0,
            wipe=False,
        )

        # (b) Bottom horizontal arrow: panel bottom width.
        bot_ay = y_bot + 42.0
        self._draw_hairline_arrow(draw, bl[0], bot_ay, br[0], bot_ay, color=navy_rgba)
        draw.text(
            _pt_xy(cx, bot_ay + 36.0),
            self._fmt_panel_cm(bottom_cm),
            font=font_dim,
            fill=navy_rgba,
            anchor="mm",
        )

        # (c) Top horizontal arrow: EXACT artwork width aligned to logo_x0..logo_x1!
        top_ay = y_top - 48.0
        self._draw_hairline_arrow(draw, logo_x0, top_ay, logo_x1, top_ay, color=navy_rgba)
        draw.text(
            _pt_xy(cx, top_ay - 30.0),
            self._fmt_cm(stamp_w_cm),
            font=font_dim,
            fill=navy_rgba,
            anchor="mm",
        )
        draw.text(
            _pt_xy(cx, top_ay + 24.0),
            "(artwork width)",
            font=font_sub,
            fill=sub_rgba,
            anchor="mm",
        )

        # (d) Right stacked vertical arrows: EXACT artwork height (logo_y0..logo_y1)
        #     and EXACT bottom clearance (logo_y1..y_bot).
        right_ax = br[0] + 62.0
        self._draw_hairline_arrow(draw, right_ax, logo_y0, right_ax, logo_y1, color=navy_rgba)
        self._draw_hairline_arrow(draw, right_ax, logo_y1, right_ax, y_bot, color=navy_rgba)

        # Subtle horizontal tick mark where the two right arrows meet (logo bottom).
        draw.line(
            [_pt_xy(right_ax - 8.0, logo_y1), _pt_xy(right_ax + 8.0, logo_y1)],
            fill=navy_rgba,
            width=max(2, int(round(1.5 * SCALE))),
        )

        # Label upper arrow (artwork height): keep clear of sloped edge & lower label.
        upper_mid_y = (logo_y0 + logo_y1) * 0.5
        lower_mid_y = (logo_y1 + y_bot) * 0.5
        # Ensure minimum vertical separation between rotated labels when logo is thin.
        if lower_mid_y - upper_mid_y < 145.0:
            upper_label_y = min(upper_mid_y, logo_y1 - 80.0)
        else:
            upper_label_y = upper_mid_y

        self._paste_rotated_label(
            page,
            (right_ax - 58.0, upper_label_y - 80.0, 48.0, 160.0),
            self._fmt_cm(stamp_h_cm),
            font_dim,
            navy_rgba,
            angle=90.0,
            wipe=False,
        )
        self._paste_rotated_label(
            page,
            (right_ax + 12.0, upper_label_y - 115.0, 40.0, 230.0),
            "(artwork height)",
            font_sub,
            sub_rgba,
            angle=90.0,
            wipe=False,
        )
        self._paste_rotated_label(
            page,
            (right_ax - 58.0, lower_mid_y - 80.0, 48.0, 160.0),
            self._fmt_cm(logo_bottom_cm),
            font_dim,
            navy_rgba,
            angle=90.0,
            wipe=False,
        )

        # Subtle printable-limits reference note under the swatches (never contradicts arrows).
        font_note = _named_font("Barlow-Regular.ttf", int(21 * SCALE))
        note = (
            f"Printable max: {self._fmt_cm(printable['max_width_cm']).replace(' cm', '')} x "
            f"{self._fmt_cm(printable['zone_height_cm'])} "
            f"(ideal height {self._fmt_cm(ideal_h_cm)})"
        )
        draw.text(_pt_xy(59.0, 1952.0), note, font=font_note, fill=sub_rgba, anchor="lm")

        # Paula's Blank_Template_2026 IMPORTANT Peerless note directly under "Panel Sample".
        self._fill_cover(page, (1515.0, 1770.0, 560.0, 210.0), (255, 255, 255))
        font_imp_hdr = _named_font("Lexend-SemiBold.ttf", int(28 * SCALE))
        font_imp_body = _named_font("Barlow-Regular.ttf", int(24 * SCALE))
        imp_x = 1526.0
        draw.text(_pt_xy(imp_x, 1796.0), "IMPORTANT", font=font_imp_hdr, fill=navy_rgba, anchor="lm")
        body_rgba = (82, 86, 98, 255)
        for idx_ln, ln in enumerate(
            (
                "• Dimensions are in CM",
                "• Print the client logo exactly like the graphic",
                "• Please follow mock-up instructions",
            )
        ):
            draw.text(
                _pt_xy(imp_x, 1838.0 + idx_ln * 32.0),
                ln,
                font=font_imp_body,
                fill=body_rgba,
                anchor="lm",
            )

    def _paste_rotated_label(
        self,
        page: PILImage.Image,
        box: tuple[float, float, float, float],
        text: str,
        font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
        fill: tuple[int, int, int, int],
        *,
        angle: float = 90.0,
        wipe: bool = True,
    ) -> None:
        """White-out a tight margin box, then paste rotated text (no bag spill)."""
        x, y, w, h = _pts(box)
        if wipe:
            draw = ImageDraw.Draw(page)
            draw.rectangle((x, y, x + w, y + h), fill=(255, 255, 255, 255))
        probe = ImageDraw.Draw(PILImage.new("RGBA", (1, 1)))
        bbox = probe.textbbox((0, 0), text, font=font)
        tw, th = max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1])
        pad = max(2, int(2 * SCALE))
        canvas = PILImage.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
        ImageDraw.Draw(canvas).text(
            (pad - bbox[0], pad - bbox[1]),
            text,
            font=font,
            fill=fill,
        )
        rot = canvas.rotate(angle, expand=True, resample=PILImage.Resampling.BICUBIC)
        px = x + max(0, (w - rot.width) // 2)
        py = y + max(0, (h - rot.height) // 2)
        page.paste(rot, (px, py), rot)

    @staticmethod
    def _fmt_cm(value: float) -> str:
        """Match Paula copy: whole centimeters drop the decimal (``2 cm``)."""
        if abs(float(value) - round(float(value))) < 0.05:
            return f"{int(round(float(value)))} cm"
        return f"{float(value):.1f} cm"

    @staticmethod
    def _fmt_panel_cm(value: float) -> str:
        """Highland-style panel callouts always keep one decimal (``20.0 cm``)."""
        return f"{float(value):.1f} cm"

    def _stamp_umbrella_panel_dims(
        self,
        page: PILImage.Image,
        spec: dict,
        job: JobSpec,
        mark: PILImage.Image | None = None,
    ) -> None:
        """Wipe baked Walk Panel Sample cm callouts; stamp active style catalog dims."""
        callouts = spec.get("panel_dim_callouts")
        if not callouts:
            return
        product_key = next(
            (
                key
                for key in job.product_keys
                if 1 in STYLE_PAGES.get(key, []) and style_family(key) == "umbrella"
            ),
            None,
        )
        if product_key is None:
            product_key = self._umbrella_product_key_for_page(job)
        if not product_key:
            return
        panel = (product_specs().get(product_key) or {}).get("panel") or {}
        if not panel:
            return
        printable = umbrella_panel_printable(product_key)
        stamped_cm: tuple[float, float] | None = None
        if mark is not None and mark.width > 0 and mark.height > 0:
            sw, sh, _applied = resolve_umbrella_logo_fit(
                float(mark.width),
                float(mark.height),
                max_width_cm=printable["max_width_cm"],
                zone_height_cm=printable["zone_height_cm"],
                ideal_height_cm=printable["ideal_height_cm"],
                mode=str(getattr(job, "logo_fit_mode", None) or "auto"),
            )
            stamped_cm = (sw, sh)

        font_name = str(callouts.get("font") or "Barlow-Regular.ttf")
        font_pt = float(callouts.get("font_pt") or 34.0)
        font = _named_font(font_name, int(font_pt * SCALE))
        fill = NAVY + (255,)
        draw = ImageDraw.Draw(page)

        for key, meta in callouts.items():
            if key in {"font", "font_pt"} or not isinstance(meta, dict):
                continue
            box = meta.get("box")
            if not box:
                continue
            kind = str(meta.get("kind") or "")
            text = ""
            if kind == "stamped":
                if stamped_cm is None:
                    continue
                text = (
                    f"Artwork {self._fmt_cm(stamped_cm[0]).replace(' cm', '')} x "
                    f"{self._fmt_cm(stamped_cm[1])}"
                )
            elif kind == "printable":
                text = (
                    f"Printable max "
                    f"{self._fmt_cm(printable['max_width_cm']).replace(' cm', '')} x "
                    f"{self._fmt_cm(printable['zone_height_cm'])} "
                    f"(ideal {self._fmt_cm(printable['ideal_height_cm'])})"
                )
            else:
                field = str(meta.get("field") or "")
                fallback = str(meta.get("fallback_field") or "")
                value = None
                for candidate in (field, fallback):
                    if not candidate or candidate not in panel:
                        continue
                    try:
                        value = float(panel[candidate])
                        break
                    except (TypeError, ValueError):
                        continue
                if value is None:
                    continue
                text = self._fmt_panel_cm(value)
            if not text:
                continue
            rotate = float(meta.get("rotate") or 0.0)
            x, y, w, h = _pts(box)
            # Extra pad kills Walk AA fringe (21.6 / 26.5 / 43.5 / 6 / 10).
            pad = int(4 * SCALE)
            draw.rectangle(
                (x - pad, y - pad, x + w + pad, y + h + pad),
                fill=(255, 255, 255, 255),
            )
            callout_font = font
            meta_pt = meta.get("font_pt")
            if meta_pt is not None:
                callout_font = _named_font(font_name, int(float(meta_pt) * SCALE))
            if abs(rotate) > 1.0:
                self._paste_rotated_label(
                    page, box, text, callout_font, fill, angle=rotate, wipe=False
                )
            else:
                anchor = str(meta.get("anchor") or "mm")
                if anchor == "lm":
                    xy = (x + int(6 * SCALE), y + h * 0.5)
                else:
                    xy = (x + w * 0.5, y + h * 0.5)
                draw.text(
                    xy,
                    text,
                    font=callout_font,
                    fill=fill,
                    anchor=anchor,
                )

    def _draw_hairline_arrow(
        self,
        draw: ImageDraw.ImageDraw,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        *,
        color: tuple[int, int, int, int] = NAVY + (255,),
    ) -> None:
        """Crisp 2 pt hairline with small triangular heads (Paula v2 proportions)."""
        px0, py0 = _pt_xy(x0, y0)
        px1, py1 = _pt_xy(x1, y1)
        stroke = max(2, int(round(2.0 * SCALE)))
        head = max(6, int(round(8.0 * SCALE)))
        half = max(3, head // 2)
        draw.line([(px0, py0), (px1, py1)], fill=color, width=stroke)
        if abs(px1 - px0) >= abs(py1 - py0):
            # Horizontal
            left, right = (px0, px1) if px0 <= px1 else (px1, px0)
            y = py0
            draw.polygon([(left, y), (left + head, y - half), (left + head, y + half)], fill=color)
            draw.polygon([(right, y), (right - head, y - half), (right - head, y + half)], fill=color)
        else:
            # Vertical
            top, bottom = (py0, py1) if py0 <= py1 else (py1, py0)
            x = px0
            draw.polygon([(x, top), (x - half, top + head), (x + half, top + head)], fill=color)
            draw.polygon([(x, bottom), (x - half, bottom - head), (x + half, bottom - head)], fill=color)

    def _stamp_backpack_dims(
        self,
        page: PILImage.Image,
        spec: dict,
        job: JobSpec,
    ) -> None:
        """Wipe baked callouts, redraw Paula hairlines, stamp placement-aware labels."""
        labels = spec.get("dim_labels") or {}
        if not labels:
            return
        place = spec.get("placement") or resolve_backpack_placement(job.panel_config)
        place_key = str(place.get("key") or "upper_center")
        art_w, art_h = spec.get("artwork_cm") or (
            float(place["width_cm"]),
            float(place["height_cm"]),
        )
        draw = ImageDraw.Draw(page)
        fill = NAVY + (255,)
        caption_fill = (110, 110, 118, 255)  # charcoal-gray like Roboto-Thin captions
        note_fill = (70, 70, 78, 255)
        font = _font(True, int(30 * SCALE))  # ~Barlow-Medium 34
        font_sm = _font(False, int(22 * SCALE))  # ~Roboto-Thin 27
        w_txt = self._fmt_cm(art_w)
        h_txt = self._fmt_cm(art_h)

        # Wipe only margin strips — never the bag body.
        for wipe_box in (
            (850.0, 2935.0, 420.0, 140.0),   # horizontal arrow + captions
            (1410.0, 2160.0, 170.0, 780.0),  # vertical arrow + captions (all placements)
            labels.get("wipe_extra"),
        ):
            if not wipe_box:
                continue
            x, y, w, h = _pts(wipe_box)
            draw.rectangle((x, y, x + w, y + h), fill=(255, 255, 255, 255))

        h_line = labels.get("h_line")
        if h_line and len(h_line) == 4:
            self._draw_hairline_arrow(draw, h_line[0], h_line[1], h_line[2], h_line[3], color=fill)
        v_line = labels.get("v_line")
        if v_line and len(v_line) == 4:
            self._draw_hairline_arrow(draw, v_line[0], v_line[1], v_line[2], v_line[3], color=fill)

        height_value = labels.get("height_value")
        if height_value:
            self._paste_rotated_label(page, height_value, h_txt, font, fill, angle=90.0)

        height_caption = labels.get("height_caption")
        if height_caption:
            self._paste_rotated_label(
                page,
                height_caption,
                "(artwork height)",
                font_sm,
                caption_fill,
                angle=90.0,
            )

        width_value = labels.get("width_value")
        if width_value:
            x, y, w, h = _pts(width_value)
            draw.rectangle((x, y, x + w, y + h), fill=(255, 255, 255, 255))
            draw.text((x + w * 0.5, y + h * 0.5), w_txt, font=font, fill=fill, anchor="mm")

        width_caption = labels.get("width_caption")
        if width_caption:
            x, y, w, h = _pts(width_caption)
            draw.rectangle((x, y, x + w, y + h), fill=(255, 255, 255, 255))
            draw.text(
                (x + w * 0.5, y + h * 0.5),
                "(artwork width)",
                font=font_sm,
                fill=caption_fill,
                anchor="mm",
            )

        note_box = labels.get("note")
        if note_box:
            x, y, w, h = _pts(note_box)
            draw.rectangle((x, y, x + w, y + h), fill=(255, 255, 255, 255))
            font_note = _font(False, int(36 * SCALE))
            draw.text(
                (x, y + h * 0.5),
                "*artwork on the",
                font=font_note,
                fill=note_fill,
                anchor="lm",
            )

        place_label_box = labels.get("place_label")
        if place_label_box:
            x, y, w, h = _pts(place_label_box)
            draw.rectangle((x, y, x + w, y + h), fill=(255, 255, 255, 255))
            # Prefer catalog callout (tracks Artwork placement dropdown).
            callout = str(place.get("callout") or place.get("label") or "upper center")
            font_place = _font(False, int(36 * SCALE))
            draw.text(
                (x, y + h * 0.5),
                callout.lower(),
                font=font_place,
                fill=note_fill,
                anchor="lm",
            )

        option_box = labels.get("option")
        if option_box:
            x, y, w, h = _pts(option_box)
            draw.rectangle((x, y, x + w, y + h), fill=(255, 255, 255, 255))
            tag = str(labels.get("option_tag") or "").strip()
            if not tag:
                tag = backpack_option_label(place_key, job.fabric_name)
            if tag and not tag.lower().startswith("option"):
                tag = f"Option {tag}" if tag.startswith("#") else f"Option #{tag}"
            font_opt = _font(True, int(64 * SCALE))
            draw.text(
                (x + w, y + h * 0.55),
                tag or "Option #1",
                font=font_opt,
                fill=fill,
                anchor="rm",
            )

    def _recolor_fabric(
        self,
        page: PILImage.Image,
        fabric: tuple[int, int, int],
        regions: list[tuple[float, float, float, float]] | None = None,
        polygons: list[list[tuple[float, float]]] | None = None,
        max_lum: float = 95,
        exclude_regions: list[tuple[float, float, float, float]] | None = None,
    ) -> PILImage.Image:
        """Shift near-black fabric pixels toward the selected color.

        Optional ``regions`` (axis-aligned) and ``polygons`` (PDF-point silhouettes)
        limit which pixels may change — used so backpack photo recolor cannot
        spill onto the model's coat, and line-art fills cover the full bag body.
        ``exclude_regions`` blocks shifts (umbrella Top View schematic ink).
        """
        import cv2
        import numpy as np

        arr = np.array(page.convert("RGBA"))
        rgb = arr[:, :, :3].astype("int16")
        lum = rgb.max(axis=2)
        chroma = rgb.max(axis=2) - rgb.min(axis=2)
        # Include soft canopy shading so light fabrics do not leave charcoal patches.
        # Backpack specs raise max_lum so handle/side midtones tint with the body.
        mask = (lum < max_lum) & (chroma < 42)
        if regions or polygons:
            allowed = np.zeros(mask.shape, dtype=bool)
            for box in regions or []:
                x, y, w, h = _pts(box)
                y1, x1 = min(mask.shape[0], y + h), min(mask.shape[1], x + w)
                allowed[max(0, y) : y1, max(0, x) : x1] = True
            if polygons:
                poly_layer = np.zeros(mask.shape, dtype=np.uint8)
                for poly in polygons:
                    if len(poly) < 3:
                        continue
                    pts = np.array([_pt_xy(float(px), float(py)) for px, py in poly], dtype=np.int32)
                    cv2.fillPoly(poly_layer, [pts], 1)
                # Pull 2px off the silhouette edge so coat fringe never picks up fabric tint.
                poly_layer = cv2.erode(poly_layer, np.ones((5, 5), np.uint8), iterations=1)
                allowed |= poly_layer.astype(bool)
            mask &= allowed
            # Drop olive/coat-like pixels that still fall inside the silhouette.
            if polygons:
                poly_only = poly_layer.astype(bool)
                g_dom = rgb[:, :, 1].astype("int16") - np.maximum(rgb[:, :, 0], rgb[:, :, 2]).astype("int16")
                fringe = poly_only & ((chroma >= 26) | (g_dom > 8))
                mask &= ~fringe
        if exclude_regions:
            for box in exclude_regions:
                x, y, w, h = _pts(box)
                y1, x1 = min(mask.shape[0], y + h), min(mask.shape[1], x + w)
                mask[max(0, y) : y1, max(0, x) : x1] = False
        if not mask.any():
            return page
        src = np.array(FABRIC_COLORS.get("Black (NRF 001)", (30, 30, 30)), dtype="int16")
        dst = np.array(fabric, dtype="int16")
        delta = dst - src
        work = rgb
        if regions:
            # Flat-art fills are often pure black (0,0,0), darker than NRF Black.
            # Lift those inside rectangular regions so handles/mesh match the body.
            # Photo polygons keep natural shading (no lift).
            region_only = np.zeros(mask.shape, dtype=bool)
            for box in regions:
                x, y, w, h = _pts(box)
                y1, x1 = min(mask.shape[0], y + h), min(mask.shape[1], x + w)
                region_only[max(0, y) : y1, max(0, x) : x1] = True
            lifted = np.maximum(rgb, src)
            work = np.where(region_only[..., None], lifted, rgb)
        for i in range(3):
            channel = work[:, :, i] + mask * delta[i]
            arr[:, :, i] = np.clip(channel, 0, 255).astype("uint8")
        return PILImage.fromarray(arr)

    def _draw_full_page(
        self,
        c: canvas.Canvas,
        image: PILImage.Image,
        size_pts: tuple[float, float],
    ) -> None:
        buf = BytesIO()
        # PNG keeps hard-edge white marks clean (JPEG fringe looks like logo spray).
        image.convert("RGB").save(buf, format="PNG", optimize=True)
        buf.seek(0)
        c.drawImage(ImageReader(buf), 0, 0, width=size_pts[0], height=size_pts[1])
