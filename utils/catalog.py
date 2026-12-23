"""Load Weatherman style, fabric, and Pantone catalog from business sources."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "assets" / "catalog" / "catalog.json"


@lru_cache(maxsize=1)
def load_catalog() -> dict[str, Any]:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def product_specs() -> dict[str, dict[str, Any]]:
    return dict(load_catalog()["styles"])


def fabric_rgb_map() -> dict[str, tuple[int, int, int]]:
    out: dict[str, tuple[int, int, int]] = {}
    for name, rec in load_catalog()["fabrics"].items():
        rgb = rec["rgb"]
        value = (int(rgb[0]), int(rgb[1]), int(rgb[2]))
        out[name] = value
        # Alias "Skyline Stripe (NRF 641)" etc. so sheet labels still resolve.
        nrf = rec.get("nrf")
        if nrf and f"(NRF {nrf})" not in str(name):
            out[f"{name} (NRF {nrf})"] = value
    return out


def resolve_fabric_rgb(name: str | None) -> tuple[int, int, int] | None:
    """Exact or NRF-tolerant fabric RGB lookup."""
    if not name:
        return None
    colors = fabric_rgb_map()
    if name in colors:
        return colors[name]
    token = " ".join(str(name).split())
    if token in colors:
        return colors[token]
    # Strip trailing "(NRF ###)" and retry bare catalog key.
    import re

    bare = re.sub(r"\s*\(NRF\s*\d+\)\s*$", "", token, flags=re.IGNORECASE).strip()
    if bare and bare in colors:
        return colors[bare]
    # Case-insensitive fallback.
    lower = {k.lower(): v for k, v in colors.items()}
    hit = lower.get(token.lower()) or lower.get(bare.lower())
    return hit


def fabric_record(name: str) -> dict[str, Any]:
    return dict(load_catalog()["fabrics"].get(name) or {})


def logo_color_names(family: str | None = None) -> list[str]:
    """Logo / graphic color options; optionally scoped to a product family."""
    out: list[str] = []
    for item in load_catalog()["logo_colors"]:
        fams = item.get("families")
        if fams is None:
            # Shared (e.g. Match uploaded art) — always available.
            out.append(str(item["name"]))
            continue
        if family is None or family in fams:
            out.append(str(item["name"]))
    return out


def logo_knockout_mode(name: str) -> str:
    for item in load_catalog()["logo_colors"]:
        if item["name"] == name:
            return str(item.get("knockout") or "none")
    return "none"


def style_family(key: str) -> str:
    spec = product_specs().get(key) or {}
    return str(spec.get("family") or "umbrella")


def style_labels(family: str | None = None) -> dict[str, str]:
    """Sidebar product labels — clean product names only (no canopy size / opening cue).

    Styles flagged ``hidden: true`` (e.g. legacy Golf 62 / Golf 68) stay in the
    catalog for backwards compatibility but are omitted from the sidebar dropdown.
    """
    labels: dict[str, str] = {}
    for key, spec in product_specs().items():
        if spec.get("hidden"):
            continue
        if family and style_family(key) != family:
            continue
        if style_family(key) in {"backpack", "hat", "poncho", "sun_shirt"}:
            labels[key] = f"{spec['display_name']} · Style #: {spec.get('style_number')}"
            continue
        name = str(spec.get("display_name") or key)
        labels[key] = name
    return labels


def fabrics_for_styles(keys: list[str], core_only: bool = False) -> list[str]:
    specs = product_specs()
    ordered: list[str] = []
    seen: set[str] = set()
    field = "core_colors" if core_only else "all_colors"
    for key in keys:
        spec = specs.get(key) or {}
        for name in spec.get(field) or spec.get("core_colors") or []:
            if name not in seen:
                seen.add(name)
                ordered.append(name)
    if not ordered:
        ordered = list(fabric_rgb_map())
    return ordered


def fabric_display_name(name: str) -> str:
    """Friendly fabric name for UI — strip trailing ``(NRF ###)`` codes."""
    import re

    token = " ".join(str(name or "").split())
    bare = re.sub(r"\s*\(NRF\s*\d+\)\s*$", "", token, flags=re.IGNORECASE).strip()
    return bare or token or "—"


def fabric_caption(name: str) -> str:
    """Sidebar / summary fabric label — color name only (no NRF / Pantone / TCX)."""
    bits = [fabric_display_name(name)]
    rec = fabric_record(name)
    if rec.get("kind") == "pattern":
        bits.append("pattern")
    return " · ".join(bits)


def fabric_sheet_lines(name: str) -> list[str]:
    """Worksheet swatch copy: NRF on line 1, Pantone on line 2 when present."""
    rec = fabric_record(name)
    nrf = rec.get("nrf")
    pantone = rec.get("pantone")
    line1 = name
    if nrf and f"(NRF {nrf})" not in name:
        line1 = f"{name} (NRF {nrf})"
    lines = [line1]
    if pantone:
        lines.append(str(pantone))
    return lines


def fabric_sheet_label(name: str) -> str:
    """Single-line Fabric Colors label: ``Steel Blue - 2374 C / 18-3921 TCX``."""
    rec = fabric_record(name)
    pantone = rec.get("pantone")
    base = fabric_sheet_lines(name)[0]
    if pantone and str(pantone) not in base:
        return f"{base} - {pantone}"
    return base


def is_full_color_logo(name: str | None) -> bool:
    """True when print ink preserves full native artwork colors (CMYK digital print)."""
    token = " ".join(str(name or "").lower().replace("-", " ").split())
    return any(k in token for k in ("full color", "match uploaded", "cmyk"))


def logo_sheet_label(name: str) -> str:
    """Logo/Graphic Colors label — Pantone White/Black C, hat White/Black, or Full Color Print."""
    if is_full_color_logo(name):
        return "Full Color Print"
    token = " ".join(str(name or "").lower().replace("-", " ").split())
    if token == "white":
        return "White"
    if token == "black":
        return "Black"
    if "white" in token:
        return "Pantone White C"
    if "black" in token:
        return "Pantone Black C"
    return str(name or "").strip() or "—"


def logo_color_record(name: str) -> dict[str, Any]:
    if is_full_color_logo(name):
        for item in load_catalog()["logo_colors"]:
            if is_full_color_logo(item.get("name")):
                return dict(item)
    for item in load_catalog()["logo_colors"]:
        if item["name"] == name:
            return dict(item)
    return {}


def logo_color_rgb(name: str) -> tuple[int, int, int]:
    rec = logo_color_record(name)
    rgb = rec.get("rgb") or [255, 255, 255]
    return int(rgb[0]), int(rgb[1]), int(rgb[2])


def logo_luminance(rgb: tuple[int, int, int]) -> float:
    return 0.2126 * float(rgb[0]) + 0.7152 * float(rgb[1]) + 0.0722 * float(rgb[2])


def is_light_logo_color(
    name: str | None = None,
    rgb: tuple[int, int, int] | None = None,
) -> bool:
    """True when print color is white / near-white (needs a dark Artwork canvas)."""
    if is_full_color_logo(name):
        return False
    token = " ".join(str(name or "").lower().replace("-", " ").split())
    if any(k in token for k in ("white", "ivory", "cream", "snow", "frost")):
        return True
    if rgb is None and name:
        rgb = logo_color_rgb(name)
    if rgb is None:
        return False
    return logo_luminance(rgb) >= 200.0


# Paula tech-pack Artwork preview canvases.
ARTWORK_BG_DARK = (44, 44, 44)  # #2C2C2C — white / light logos
ARTWORK_BG_LIGHT = (245, 245, 245)  # #F5F5F5 — dark logos
ARTWORK_BORDER_DARK = (58, 58, 58)
ARTWORK_BORDER_LIGHT = (226, 232, 240)


def artwork_preview_bg(
    name: str | None = None,
    rgb: tuple[int, int, int] | None = None,
) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """Return (background_rgb, border_rgb) for the top-right Artwork card."""
    if is_light_logo_color(name, rgb):
        return ARTWORK_BG_DARK, ARTWORK_BORDER_DARK
    return ARTWORK_BG_LIGHT, ARTWORK_BORDER_LIGHT


def backpack_placements(product_key: str = "venture_dry_pack") -> dict[str, dict[str, Any]]:
    """Placement modes for Venture Dry Pack (Style #: 40002) and siblings."""
    spec = product_specs().get(product_key) or {}
    raw = spec.get("placements") or {}
    out: dict[str, dict[str, Any]] = {}
    for key, rec in raw.items():
        out[str(key)] = dict(rec)
    return out


def backpack_placement_labels(product_key: str = "venture_dry_pack") -> dict[str, str]:
    """Map placement key → UI label."""
    return {
        key: str(rec.get("label") or key.replace("_", " ").title())
        for key, rec in backpack_placements(product_key).items()
    }


def resolve_backpack_placement(
    panel_config: str | None,
    product_key: str = "venture_dry_pack",
) -> dict[str, Any]:
    """Resolve a panel_config label/key to placement dims for Style #: 40002."""
    placements = backpack_placements(product_key)
    default_key = str(
        (product_specs().get(product_key) or {}).get("default_placement") or "upper_center"
    )
    token = " ".join(str(panel_config or "").lower().replace("-", " ").split())
    key = default_key
    if token in placements:
        key = token
    else:
        # Exact label match first (avoids "center" matching "Upper center").
        for cand, rec in placements.items():
            label = " ".join(str(rec.get("label") or "").lower().split())
            if token and token == label:
                key = cand
                break
        else:
            if "lower" in token or "right" in token:
                key = "lower_right_center" if "lower_right_center" in placements else key
            elif "upper" in token:
                key = "upper_center" if "upper_center" in placements else key
            elif token == "center" or token == "dead center" or token == "centre":
                key = "center" if "center" in placements else key
    rec = dict(placements.get(key) or placements.get(default_key) or {})
    if not rec:
        rec = {
            "label": "Upper center",
            "width_cm": 13.3,
            "height_cm": 3.7,
        }
    rec["key"] = key if key in placements else default_key
    rec.setdefault("label", key.replace("_", " ").title())
    # Worksheet sub-line under Graphic Sample Option #N — tracks Artwork placement.
    rec.setdefault(
        "callout",
        str(rec.get("label") or key.replace("_", " ")).lower(),
    )
    rec.setdefault("width_cm", 13.3)
    rec.setdefault("height_cm", 3.7)
    return rec


def backpack_option_label(placement_key: str, fabric_name: str | None = None) -> str:
    """Graphic Sample option tag from Artwork placement only.

    Upper center → #1, Center → #4, Lower right center → #7. Fabric colorways
    still select Paula pages #2/#3/#5/#6/#8/#9 for Front View / swatches, but the
    worksheet always labels the placement option (not the fabric variant).
    """
    _ = fabric_name
    return {
        "upper_center": "#1",
        "center": "#4",
        "lower_right_center": "#7",
    }.get(str(placement_key or ""), "#1")


def hat_placements(product_key: str = "trek_all_weather_hat") -> dict[str, dict[str, Any]]:
    """Placement modes for Trek All-Weather Hat (Style #: 40001)."""
    spec = product_specs().get(product_key) or {}
    raw = spec.get("placements") or {}
    out: dict[str, dict[str, Any]] = {}
    for key, rec in raw.items():
        out[str(key)] = dict(rec)
    return out


def hat_placement_labels(product_key: str = "trek_all_weather_hat") -> dict[str, str]:
    """Map hat placement key → UI label."""
    return {
        key: str(rec.get("label") or key.replace("_", " ").title())
        for key, rec in hat_placements(product_key).items()
    }


def resolve_hat_placement(
    panel_config: str | None,
    product_key: str = "trek_all_weather_hat",
) -> dict[str, Any]:
    """Resolve a panel_config label/key to Trek hat placement dims."""
    placements = hat_placements(product_key)
    default_key = str(
        (product_specs().get(product_key) or {}).get("default_placement") or "side_view"
    )
    token = " ".join(str(panel_config or "").lower().replace("-", " ").split())
    key = default_key
    if token in placements:
        key = token
    else:
        for cand, rec in placements.items():
            label = " ".join(str(rec.get("label") or "").lower().split())
            callout = " ".join(str(rec.get("callout") or "").lower().split())
            if token and (token == label or token == callout):
                key = cand
                break
        else:
            if "front" in token:
                key = "front_view" if "front_view" in placements else key
            elif "side" in token:
                key = "side_view" if "side_view" in placements else key
    rec = dict(placements.get(key) or placements.get(default_key) or {})
    if not rec:
        rec = {"label": "Side view", "width_cm": 2.4, "height_cm": 2.4}
    rec["key"] = key if key in placements else default_key
    rec.setdefault("label", key.replace("_", " ").title())
    rec.setdefault(
        "callout",
        str(rec.get("label") or key.replace("_", " ")).lower(),
    )
    rec.setdefault("width_cm", 2.4)
    rec.setdefault("height_cm", 2.4)
    return rec


def fabric_inner_label(name: str) -> str | None:
    """Optional inner-color caption for dual-layer products (e.g. hats)."""
    rec = fabric_record(name)
    inner = rec.get("inner_color")
    return str(inner) if inner else None


def poncho_placements(product_key: str = "stride_pullover_poncho") -> dict[str, dict[str, Any]]:
    """Placement modes for Stride Pullover Poncho (Style #: 23001)."""
    spec = product_specs().get(product_key) or {}
    raw = spec.get("placements") or {}
    out: dict[str, dict[str, Any]] = {}
    for key, rec in raw.items():
        out[str(key)] = dict(rec)
    return out


def poncho_placement_labels(product_key: str = "stride_pullover_poncho") -> dict[str, str]:
    """Map poncho placement key → UI label."""
    return {
        key: str(rec.get("label") or key.replace("_", " ").title())
        for key, rec in poncho_placements(product_key).items()
    }


def resolve_poncho_placement(
    panel_config: str | None,
    product_key: str = "stride_pullover_poncho",
) -> dict[str, Any]:
    """Resolve a panel_config label/key to Stride poncho placement dims."""
    placements = poncho_placements(product_key)
    default_key = str(
        (product_specs().get(product_key) or {}).get("default_placement") or "front_view"
    )
    token = " ".join(str(panel_config or "").lower().replace("-", " ").split())
    key = default_key
    if token in placements:
        key = token
    else:
        for cand, rec in placements.items():
            label = " ".join(str(rec.get("label") or "").lower().split())
            callout = " ".join(str(rec.get("callout") or "").lower().split())
            if token and (token == label or token == callout):
                key = cand
                break
        else:
            if "back" in token:
                key = "back_view" if "back_view" in placements else key
            elif "front" in token or "chest" in token:
                key = "front_view" if "front_view" in placements else key
    rec = dict(placements.get(key) or placements.get(default_key) or {})
    if not rec:
        rec = {"label": "Front view", "width_cm": 7.0, "height_cm": 7.0}
    rec["key"] = key if key in placements else default_key
    rec.setdefault("label", key.replace("_", " ").title())
    rec.setdefault(
        "callout",
        str(rec.get("label") or key.replace("_", " ")).lower(),
    )
    rec.setdefault("width_cm", 7.0)
    rec.setdefault("height_cm", 7.0)
    return rec


def sun_shirt_placements(product_key: str = "upf_hooded_sun_shirt") -> dict[str, dict[str, Any]]:
    """Placement modes for Sun Shirt styles (HS01 / BS01)."""
    spec = product_specs().get(product_key) or {}
    raw = spec.get("placements") or {}
    out: dict[str, dict[str, Any]] = {}
    for key, rec in raw.items():
        out[str(key)] = dict(rec)
    return out


def sun_shirt_placement_labels(product_key: str = "upf_hooded_sun_shirt") -> dict[str, str]:
    """Map sun shirt placement key → UI label."""
    return {
        key: str(rec.get("label") or key.replace("_", " ").title())
        for key, rec in sun_shirt_placements(product_key).items()
    }


def resolve_sun_shirt_placement(
    panel_config: str | None,
    product_key: str = "upf_hooded_sun_shirt",
) -> dict[str, Any]:
    """Resolve a panel_config label/key to sun shirt Front-view placement dims."""
    placements = sun_shirt_placements(product_key)
    default_key = str(
        (product_specs().get(product_key) or {}).get("default_placement") or "front_view"
    )
    token = " ".join(str(panel_config or "").lower().replace("-", " ").split())
    key = default_key
    if token in placements:
        key = token
    else:
        for cand, rec in placements.items():
            label = " ".join(str(rec.get("label") or "").lower().split())
            callout = " ".join(str(rec.get("callout") or "").lower().split())
            if token and (token == label or token == callout or token in callout):
                key = cand
                break
        else:
            if "front" in token or "chest" in token:
                key = "front_view" if "front_view" in placements else key
    rec = dict(placements.get(key) or placements.get(default_key) or {})
    if not rec:
        rec = {
            "label": "Front view",
            "callout": "Upper left chest area on the front only",
            "width_cm": 4.1,
            "height_cm": 4.1,
        }
    rec["key"] = key if key in placements else default_key
    rec.setdefault("label", "Front view")
    rec.setdefault("callout", "Upper left chest area on the front only")
    rec.setdefault("width_cm", 4.1)
    rec.setdefault("height_cm", 4.1)
    return rec


def is_light_fabric(name: str | None = None, rgb: tuple[int, int, int] | None = None) -> bool:
    """True when canopy/fabric needs a dark print ink for contrast."""
    token = " ".join(str(name or "").lower().replace("-", " ").split())
    if any(
        k in token
        for k in (
            "white",
            "bone",
            "butter",
            "cream",
            "ivory",
            "canyon glow",
            "sunlit",
            "blush",
            "yellow",
            "neon yellow",
        )
    ):
        return True
    if rgb is None and name:
        rgb = fabric_rgb_map().get(str(name))
    if rgb is None:
        return False
    return logo_luminance(rgb) >= 170.0


def default_logo_color_for_fabric(
    fabric_name: str | None,
    family: str | None = "umbrella",
) -> str:
    """Suggested Logo / graphic color for a fabric colorway.

    Umbrella / backpack: light canopies → Pantone Black C, else White C.
    Hats / ponchos / sun shirts: light outers → Black, else White.
    """
    fam = str(family or "umbrella")
    light = is_light_fabric(fabric_name)
    if fam in {"hat", "poncho", "sun_shirt"}:
        return "Black" if light else "White"
    return "Pantone Black C" if light else "Pantone White C"


# Aspect above this → treat as rectangular / wide (Paula Logo Size sheet).
UMBRELLA_WIDE_ASPECT = 1.2


def umbrella_panel_printable(product_key: str) -> dict[str, float]:
    """Paula printable-area numbers for an umbrella style (cm)."""
    styles = product_specs()
    panel = dict((styles.get(product_key) or {}).get("panel") or {})
    aw = float(panel.get("artwork_width_cm") or 21.6)
    ah = float(panel.get("artwork_height_cm") or panel.get("logo_height_cm") or 10.0)
    ideal = float(panel.get("ideal_height_cm") or panel.get("logo_height_cm") or ah)
    top_m = float(panel.get("printable_top_margin_cm") or 0.0)
    bot_m = float(
        panel.get("printable_bottom_margin_cm")
        or panel.get("logo_bottom_offset_cm")
        or 0.0
    )
    return {
        "max_width_cm": aw,
        "zone_height_cm": ah,
        "ideal_height_cm": ideal,
        "top_margin_cm": top_m,
        "bottom_margin_cm": bot_m,
    }


def resolve_umbrella_logo_fit(
    logo_w: float,
    logo_h: float,
    *,
    max_width_cm: float,
    zone_height_cm: float,
    ideal_height_cm: float,
    mode: str = "auto",
) -> tuple[float, float, str]:
    """Size a logo inside Paula's printable box.

    Returns ``(width_cm, height_cm, applied_mode)`` where applied_mode is
    ``max_width`` or ``ideal_height``.

    - Rectangular / wide (aspect > 1.2): fit to max printable width, clamp height.
    - Square / tall (aspect <= 1.2): fit to ideal height, center in the zone.
    """
    w = max(float(logo_w), 1e-6)
    h = max(float(logo_h), 1e-6)
    aspect = w / h
    raw = str(mode or "auto").strip().lower()
    if raw in {"max_width", "rectangular", "width"}:
        applied = "max_width"
    elif raw in {"ideal_height", "square", "height"}:
        applied = "ideal_height"
    else:
        applied = "max_width" if aspect > UMBRELLA_WIDE_ASPECT else "ideal_height"

    max_w = max(float(max_width_cm), 1e-6)
    zone_h = max(float(zone_height_cm), 1e-6)
    ideal_h = max(min(float(ideal_height_cm), zone_h), 1e-6)

    if applied == "max_width":
        out_w = max_w
        out_h = out_w / aspect
        if out_h > zone_h:
            out_h = zone_h
            out_w = out_h * aspect
            if out_w > max_w:
                out_w = max_w
                out_h = out_w / aspect
    else:
        out_h = ideal_h
        out_w = out_h * aspect
        if out_w > max_w:
            out_w = max_w
            out_h = out_w / aspect
            if out_h > zone_h:
                out_h = zone_h
                out_w = out_h * aspect

    return (round(out_w, 2), round(out_h, 2), applied)
