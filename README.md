# Weatherman Virtual Mockup Creator

Internal Streamlit tool for Weatherman sales and operations. It stamps a client
logo onto the official production-worksheet pages and exports a multi-page PDF
proof that mirrors Weatherman production sheets (front, sizing, sleeve, and
related views).

**Live app:** [virtual-mockup on Streamlit Cloud](https://virtual-mockup-85kxgyfvpa82a669bqjuqg.streamlit.app/)  
**Repos:** [mg22mex/virtual-mockup](https://github.com/mg22mex/virtual-mockup) · [WeathermanInc/virtual-mockup](https://github.com/WeathermanInc/virtual-mockup)

---

## Suggested GitHub description

> Internal Weatherman Streamlit app that stamps vector client logos onto official production worksheets and exports multi-page PDF proofs for Umbrella, Backpack, Hat, Poncho, and Sun Shirt styles.

**Topics (optional):** `streamlit` · `weatherman` · `umbrella` · `backpack` · `hat` · `poncho` · `sun-shirt` · `mockup` · `pdf` · `pillow` · `opencv`

---

## What it does

1. Operator fills a blank **job ticket** (client, product family, styles, fabric, logo color, year).
2. Uploads **vector** artwork only: SVG, AI, CDR, PDF, EPS.
3. App serves or stamps the official worksheet for that family:
   - **Umbrella** — clears sample marks on worksheet rasters, recolors fabric, stamps client logo.
   - **Backpack** — 1:1 Paula Venture Dry Pack pages via `BACKPACK_STATIC_PAGE_MAP` (fabric × placement); Artwork box + logo swatch follow Logo / graphic color; Front View / tech-pack Proper can recolor in place for Black C.
   - **Hat** — 1:1 Paula Trek All-Weather Hat pages via `HAT_STATIC_PAGE_MAP` (fabric × Side/Front) from `Hats-Mockups.pdf`.
   - **Poncho** — 1:1 Paula Stride Pullover Poncho pages via `PONCHO_STATIC_PAGE_MAP` (fabric × Front/Back) from `Ponchos-Mockups.pdf`; photo + Artwork + GS / tech-pack draw stamps; Logo inks White / Black / Match uploaded art.
   - **Sun Shirt** — 1:1 Paula pages via `SUN_SHIRT_STATIC_PAGE_MAP` (product × fabric) from `Sun-Shirts-Mockups.pdf`; Front view upper-left chest only. Pipeline: lifestyle **photo heal** (fabric disc fill clears baked Mubadala before stamp) → **Artwork** plate (Paula sheet sample) → **Graphic Sample** 41 mm (`wipe: match_artwork`, same RGB as Artwork, not darker catalog NRF) → tech-pack **draw** (local body fabric circle). Logo inks White / Black / Match uploaded art.
4. On-screen proof shows the official pages; **Generate** writes a PDF for download.

### Product families

| Family | Styles | Notes |
|--------|--------|--------|
| Umbrella | Walk, Stick, Golf Essential / 62 / 68, Trek, Travel, Collapsible, Kids | Fabric NRF/TCX from wholesale Color Reference (e.g. Skyline Stripe **641**, Colorstorm **840**). Light fabrics default to Pantone Black C; dark to White C. |
| Backpack | Venture Dry Pack (Style #: 40002) | Placements: Upper center / Center / Lower right center × Black / Steel Blue / Sage. |
| Hat | Trek All-Weather Hat (Style #: 40001) | Placements: Side view / Front view × Navy (411) / Sage (311) / Bone (202). Logo inks: White, Black, Match uploaded art. |
| Poncho | Stride Pullover Poncho (Style #: 23001) | Placements: Front view (upper right chest) / Back view × Navy (411) / Sage (310) / Bone (920) / Chocolate (201). Logo inks: White, Black, Match uploaded art. Worksheet **#4**. |
| Sun Shirt | UPF 50+ Hooded (HS01), Bamboo UPF 20+ (BS01) | Placement: Front view (upper left chest) only. HS01: White / Navy / Sage / River Mist. BS01: White / Iron Sage / River Mist / Canyon Glow. Photo heal + Artwork/GS color-locked plate sample + tech-pack draw. Logo inks: White, Black, Match uploaded art. Worksheet **#5**. |

Artwork bounds follow Weatherman production standards (e.g. 21.6 cm × 10 cm Walk/Golf panels; hat marks 2.4–2.5 cm; poncho Graphic Sample 7 × 7 cm; sun shirt Graphic Sample 41 × 41 mm).

---

## Stack

| Layer | Choice |
|--------|--------|
| UI | Streamlit (`app.py`) |
| Imaging | Pillow, OpenCV (headless) |
| Vectors | PyMuPDF on Cloud; Ghostscript via `packages.txt` for EPS; optional local `rsvg` / Poppler / ImageMagick |
| PDF export | ReportLab (umbrella rasters) · PyMuPDF `insert_pdf` (backpack / hat / poncho / sun shirt static pages) |
| Fonts | Vendored Liberation Sans under `assets/fonts/` |

Processing stays in `utils/`; UI stays in `app.py`. Do not rebuild worksheets from
scratch in ReportLab — stamp onto the official page templates in
`assets/templates/official/`, or extract 1:1 pages from Paula PDFs for backpack/hat/poncho/sun shirt.

---

## Project layout

```
app.py                      # Streamlit dashboard
requirements.txt            # Python deps (wheels-only for Cloud)
Hats-Mockups.pdf            # Paula Trek All-Weather Hat worksheets (static map)
Ponchos-Mockups.pdf         # Paula Stride Pullover Poncho worksheets (static map)
Sun-Shirts-Mockups.pdf      # Paula HS01 / BS01 Sun Shirt worksheets (static map)
Proper Brands x WM … v2.pdf # Paula Venture Dry Pack worksheets (static map)
assets/
  catalog/catalog.json      # Fabrics, styles, logo colors, placements
  fonts/                    # Liberation Sans for Cloud
  templates/official/       # Official umbrella worksheet page rasters
  templates/wm_mark.png     # Circular mark (collapsed sidebar icon)
  weatherman-header-logo.png  # Sidebar wordmark (mark + "weatherman")
  weatherman-header-logo.svg  # Vector sibling of the wordmark
utils/                      # Export, render, vectors, catalog, project guide
skills/                     # Lightweight job memory & asset log
scripts/keep_streamlit_awake.py  # Playwright wake for Community Cloud (Option 1)
scripts/keepalive.py        # Legacy alias → keep_streamlit_awake.py
.github/workflows/          # keep-streamlit-awake.yml (6h schedule)
.streamlit/config.toml      # Weatherman corporate-gifting theme (orange accent)
```

Local-only (gitignored): `.venv/`, `data/`, `output/`, `assets/logos/`, screen
recordings, IDE workspaces, Streamlit log dumps, and large proprietary sheets
such as the original umbrella mockup PDF / M13 backpack options. Tracked Paula
maps: `Hats-Mockups.pdf`, `Ponchos-Mockups.pdf`, `Sun-Shirts-Mockups.pdf`, Umbrella v2 Venture Dry Pack PDF.

---

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Optional system tools (improves some vector edge cases locally):

- `rsvg-convert` (librsvg)
- Ghostscript (`gs`) — **required for `.eps`** (and some Illustrator `.ai` files)
- Poppler (`pdftocairo`)
- ImageMagick (`magick`)

Cloud installs Ghostscript from root `packages.txt` (apt). SVG/PDF still use
PyMuPDF from `requirements.txt` with no system tools.

---

## Deploy on Streamlit Community Cloud

1. Push `main` to GitHub (`mg22mex` and/or `WeathermanInc`).
2. At [share.streamlit.io](https://share.streamlit.io), New app → this repo → `app.py`.
3. Prefer **Python 3.12** in Advanced settings if offered. If the platform
   provisions **3.14**, current `requirements.txt` is written for 3.14 wheels
   (`numpy>=2.3`, `--only-binary=:all:`).
4. Wait for `Uvicorn server started` / `Updated app!`.

### Dependencies note

`requirements.txt` forces **binary wheels only**. Compiling Pillow/numpy from
source fails on Cloud (no zlib/JPEG headers). Do not remove `--only-binary=:all:`
without adding apt build packages.

**Python version:** In Community Cloud → app ⋮ → Settings → **Advanced settings**,
prefer **Python 3.12** (not 3.14). Cold OpenCV/PyMuPDF import is much faster on
3.12; changing Python requires delete + redeploy (runtime.txt is ignored).

**Blank blue spinner after “Uvicorn server started”:** Uvicorn only means the
server process is up — the first browser session still runs `app.py` (including
OpenCV/PyMuPDF import at module load). Prefer Python **3.12**, reboot after
deploys, and avoid lazy-import + `st.rerun()` boot gates (they caused Cloud
import loops).

### Keep-awake (Playwright + GitHub Actions)

Community Cloud can hibernate idle apps (“Zzz” / **Yes, get this app back up!**).
Plain `curl` only hits the static shell — a real browser session is required.

**Option 1 (in repo):** workflow **Keep Streamlit awake**
(`.github/workflows/keep-streamlit-awake.yml`) runs Playwright Chromium every
**6 hours** (`0 */6 * * *`) and on **workflow_dispatch**. Script:
`scripts/keep_streamlit_awake.py`.

1. Loads `STREAMLIT_APP_URLS` (comma- or newline-separated list) or falls back
   to `STREAMLIT_APP_URL` / the live default.
2. Opens each URL in headless Chromium independently.
3. If the hibernation / wake CTA is present, clicks it.
4. Waits until the main Streamlit app frame (`stApp`) is attached, holds the
   session briefly, logs per-URL PASS/FAIL, and exits non-zero if any fail.

Setup:

- GitHub → repo → **Settings** → **Secrets and variables** → **Actions**
  - Preferred variable/secret: `STREAMLIT_APP_URLS` (internal + customer), e.g.

    ```
    https://virtual-mockup-….streamlit.app/,https://customer-app-….streamlit.app/
    ```

  - Or single-URL fallback: `STREAMLIT_APP_URL`
- Manual run: **Actions** → **Keep Streamlit awake** → **Run workflow**
- Local smoke test (needs Playwright + Chromium):

```bash
pip install playwright && playwright install chromium
STREAMLIT_APP_URLS='https://internal.streamlit.app/,https://customer.streamlit.app/' \
  python scripts/keep_streamlit_awake.py
```

Keep-alive reduces **sleep**; it does not speed up a full env rebuild after
dependency changes or a dashboard reboot. The legacy workflow
`.github/workflows/keepalive.yml` is a no-op redirect.

---

## Operator notes

- Job ticket starts **blank** — no Proper demo defaults.
- Choose **product family** first via the sidebar pills (Umbrella / Backpack / Hat / Poncho / Sun Shirt) — no help tooltip on that label.
- Branding: left sidebar shows the Weatherman wordmark (`assets/weatherman-header-logo.png`); collapsed chrome uses `wm_mark.png`.
- Theme tokens live in `.streamlit/config.toml` and `_inject_weatherman_styles()` (`#f8f7f2` surface, `#e5e2dc` borders, `#ef4e23` active/CTA).
- Upload vector logos only (no PNG/JPG).
- Select products before fabric options appear; fabric change suggests a contrast-safe logo color (overridable).
- Fill required ticket fields (including worksheet year) before the proof builds.
- Walk + Golf Essential → multi-page PDF when both are selected.
- Backpack / Hat / Poncho / Sun Shirt proofs are exact Paula page extracts keyed by fabric × placement (Sun Shirt: product × fabric).

---

## Shopify custom-order CTA

Public customers on the corporate custom-order page can **upload a logo** (existing Artwork field) **or** **create a mockup** (this app), then attach the PDF proof back on the form.

```mermaid
flowchart LR
  A[Shopify inquiry form] -->|Upload logo| B[Artwork file input]
  A -->|Create a mockup| C[Streamlit customer mode]
  C --> D[Download PDF proof]
  D --> E[Upload PDF and or logo on form]
  B --> F[Submit inquiry]
  E --> F
```

### Query params (customer mode)

| Param | Purpose |
|-------|---------|
| `mode=customer` | Simplified public UI (“Build your mockup”); hides internal job-ticket fields |
| `return=<url>` | Safe return link after download (hosts: `weatherman.com`, `*.myshopify.com`, `*.shopifypreview.com`) |
| `family=` | Optional preselect: `umbrella` · `backpack` · `hat` · `poncho` · `sun_shirt` |

Example:

`https://virtual-mockup-85kxgyfvpa82a669bqjuqg.streamlit.app/?mode=customer&return=https%3A%2F%2Fweatherman.com%2Fpages%2F…`

Without `mode=customer`, the app stays the internal sales job ticket.

### Theme snippet

Paste [`docs/shopify-artwork-cta.liquid`](docs/shopify-artwork-cta.liquid) into a **Custom Liquid** section above Artwork Upload (Qikify / template `custom-2026-2`).

The snippet includes:

1. **DOM auto-injector** — finds Qikify “Artwork Upload” / `input[type=file]` and inserts the dual-path card (`.wm-mockup-cta`) above it at runtime (sidebar Custom Liquid placement is fine; `MutationObserver` re-anchors after Qikify re-renders)
2. Dual-path UI (Option A upload · Option B Create a mockup → `#EF4E23` CTA, `?mode=customer`)
3. **Vector Upload Guard v4** — theme-only script that restricts the Qikify file input to `.ai` `.eps` `.cdr` `.pdf` `.svg` (fixed error banner; does not edit Qikify)

- **QA first** on Hidden page **VM Corporate Gifting and Custom Orders**; open via Admin → Preview.
- Set `mockup_return` in the snippet to a stable storefront URL before promoting to **NEW Corporate Gifting and Custom Orders**.
- Community Cloud app must remain **Public**. Preview/`preview_key` links can expire — re-Preview from Admin if needed.
- If Guard v4 / CTA injector was already pasted elsewhere on the theme, remove duplicates (both scripts are idempotent via `__vectorUploadGuardV4` / `__wmMockupCtaInjectorV1`).

---

## Architecture diagrams

### Operator pipeline

```mermaid
flowchart LR
  A[Job ticket] --> B[Vector logo upload]
  B --> C[Rasterize artwork]
  C --> D{Family}
  D -->|Umbrella| E[Erase · recolor · stamp]
  D -->|Backpack / Hat / Poncho / Sun Shirt| F[Static Paula page map]
  E --> G[On-screen proof]
  F --> G
  G --> H[PDF export]
```

### Module layout

```mermaid
flowchart TB
  subgraph UI["app.py · Streamlit"]
    T[Job ticket]
    P[Worksheet preview]
    X[PDF download]
  end
  subgraph Utils["utils/"]
    V[vectors.py · PyMuPDF]
    E[exporter.py · stamp + PDF]
    R[renderer.py · logo prep · page maps]
    C[catalog.json]
  end
  T --> E
  T --> V
  V --> R
  R --> E
  C --> E
  E --> P
  E --> X
```

### Official page mapping

```mermaid
flowchart TB
  subgraph Stick["Walk / Stick family"]
    S1[Official page 1 · Walk sheet]
  end
  subgraph Golf["Golf Essential / 62 / 68"]
    G2[Page 2 · Golf Essential]
    G3[Page 3 · Graphic sizing]
    G4[Page 4 · Sleeve]
  end
  subgraph Pack["Backpack"]
    B1[Venture Dry Pack · BACKPACK_STATIC_PAGE_MAP]
  end
  subgraph Hat["Hat"]
    H1[Trek All-Weather Hat · HAT_STATIC_PAGE_MAP]
  end
  subgraph Poncho["Poncho"]
    P1[Stride Pullover Poncho · PONCHO_STATIC_PAGE_MAP]
  end
  subgraph SunShirt["Sun Shirt"]
    SS1[HS01 / BS01 · SUN_SHIRT_STATIC_PAGE_MAP]
  end
  Job[Selected products] --> Stick
  Job --> Golf
  Job --> Pack
  Job --> Hat
  Job --> Poncho
  Job --> SunShirt
```

### Build timeline

```mermaid
timeline
  title Virtual Mockup · 2026
  section Foundation
    Aug 16 : Initial Streamlit stamp pipeline
           : Cloud wheels · keep-alive · docs
  section Accessories
    Sep : Venture Dry Pack static page map
        : Artwork box · logo swatch · in-place Black C
  section Hats and colorways
    Oct 26 : Trek All-Weather Hat · Hats-Mockups.pdf map
           : Umbrella NRF sync · Skyline 641 · Colorstorm 840
  section Ponchos
    Oct 26 : Stride Pullover Poncho · Ponchos-Mockups.pdf map
  section Sun Shirts
    Oct 26 : HS01 / BS01 · Sun-Shirts-Mockups.pdf map
    Oct 28 : Photo heal clears baked chest mark
           : GS 41 mm match_artwork · same plate RGB as Artwork
  section Shopify CTA
    Nov 3 : Customer mode · download-and-reattach artwork bridge
```

The same diagrams and live metrics appear in the Streamlit UI under
**About this tool · diagrams, stats, timeline**.

---

## Development rules (short)

See `.cursorrules` for production constraints: keep exact panel mappings and
scale factors, keep UI decoupled from `utils/`, keep backpack/hat/poncho/sun shirt
static page maps intact, keep sun shirt photo heal + Artwork/GS `match_artwork`
plate sync, and keep generated proofs aligned with official Front / Top /
Sleeve / Flat / Side / Hat Side-Front / Poncho Front-Back / Sun Shirt Front layouts.
