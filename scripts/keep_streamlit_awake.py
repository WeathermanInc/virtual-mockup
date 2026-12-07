#!/usr/bin/env python3
"""Wake Streamlit Community Cloud app(s) with a real Chromium session.

Plain HTTP hits only the static shell. Community Cloud wakes the Python
process when a browser loads the page, runs JS, and (if needed) clicks the
hibernation prompt.

Configure one or more live URLs via:

- ``STREAMLIT_APP_URLS`` — comma- and/or newline-separated list (preferred when
  keeping both internal and customer apps awake)
- ``STREAMLIT_APP_URL`` — single-URL fallback when ``STREAMLIT_APP_URLS`` is unset
"""

from __future__ import annotations

import os
import re
import sys
import time

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

# Defaults: primary README app + secondary Cloud deploy (Paula / ops proofs).
_DEFAULT_URL = (
    "https://virtual-mockup-85kxgyfvpa82a669bqjuqg.streamlit.app/,"
    "https://virtual-mockup-fqnqnf8c2kycudfruklcw8.streamlit.app/"
)

WAKE_BUTTON_LABELS = (
    "Yes, get this app back up!",
    "Yes, get this app back up",
    "Get this app back up",
    "Wake up",
    "Restart this app",
)

SLEEP_HINTS = (
    "zzz",
    "get this app back up",
    "app is asleep",
    "app is sleeping",
    "waking up",
    "please wait while we wake",
)


def _normalize_url(raw: str) -> str:
    token = raw.strip().strip("'\"")
    if not token:
        return ""
    return token.rstrip("/") + "/"


def _app_urls() -> list[str]:
    """Resolve target URLs from ``STREAMLIT_APP_URLS`` or ``STREAMLIT_APP_URL``."""
    multi = (os.environ.get("STREAMLIT_APP_URLS") or "").strip()
    single = (os.environ.get("STREAMLIT_APP_URL") or "").strip()
    raw = multi or single or _DEFAULT_URL
    parts = re.split(r"[\s,]+", raw)
    urls: list[str] = []
    seen: set[str] = set()
    for part in parts:
        url = _normalize_url(part)
        if not url or url in seen:
            continue
        seen.add(url)
        urls.append(url)
    if not urls:
        raise SystemExit(
            "No Streamlit URLs configured — set STREAMLIT_APP_URLS or STREAMLIT_APP_URL"
        )
    return urls


def _hold_seconds() -> int:
    return max(5, int(os.environ.get("KEEPALIVE_HOLD_SECONDS", "45")))


def _page_looks_asleep(page) -> bool:
    """True when the sleep / wake shell is visible (not the running app)."""
    try:
        body = (page.inner_text("body", timeout=5_000) or "").lower()
    except PlaywrightTimeout:
        body = ""
    if any(hint in body for hint in SLEEP_HINTS):
        return True
    for label in WAKE_BUTTON_LABELS:
        try:
            if page.get_by_role("button", name=label).count():
                return True
        except Exception:
            continue
    return False


def _click_wake_if_needed(page) -> bool:
    """Click a wake/restart control when present. Returns True if clicked."""
    for label in WAKE_BUTTON_LABELS:
        button = page.get_by_role("button", name=label)
        try:
            if not button.count():
                continue
        except Exception:
            continue
        print(f"  Hibernation UI detected — clicking: {label!r}")
        button.first.click()
        page.wait_for_load_state("domcontentloaded", timeout=180_000)
        return True
    return False


def _wait_for_app_frame(page, timeout_ms: int = 180_000) -> None:
    """Confirm the main Streamlit iframe / app shell is up after wake."""
    deadline = time.time() + timeout_ms / 1000.0
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            # Running apps expose an iframe; sleep shell usually does not.
            frame = page.frame_locator('iframe[title="streamlitApp"]')
            # Any stable root node inside the iframe means the app booted.
            frame.locator("[data-testid='stApp']").first.wait_for(
                state="attached", timeout=8_000
            )
            print("  Main Streamlit app frame is attached.")
            return
        except Exception as exc:
            last_err = exc
        # Fallback: top-level stApp (some Cloud shells mount without iframe).
        try:
            page.locator("[data-testid='stApp']").first.wait_for(
                state="attached", timeout=3_000
            )
            if not _page_looks_asleep(page):
                print("  Main Streamlit app root is attached (no iframe).")
                return
        except Exception as exc:
            last_err = exc
        time.sleep(2)
    raise RuntimeError(
        f"Streamlit app frame did not become ready within {timeout_ms}ms"
        + (f" ({last_err})" if last_err else "")
    )


def _wake_one(page, url: str, hold: int) -> None:
    """Wake a single app URL; raises on failure."""
    print(f"Opening {url}")
    page.goto(url, wait_until="domcontentloaded", timeout=180_000)
    # Allow the sleep shell / wake CTA to paint.
    time.sleep(5)

    if _page_looks_asleep(page):
        print("  App appears hibernated / sleeping.")
        if not _click_wake_if_needed(page):
            print(
                "  Sleep hints present but no wake button matched; "
                "waiting for auto-wake…",
                file=sys.stderr,
            )
    else:
        print("  No hibernation prompt detected.")

    _wait_for_app_frame(page)
    print(f"  Holding session open for {hold}s")
    time.sleep(hold)

    if _page_looks_asleep(page):
        raise RuntimeError("sleep UI still visible after hold")

    title = page.title()
    print(f"  OK — page title={title!r}")


def main() -> int:
    urls = _app_urls()
    hold = _hold_seconds()
    print(f"Keep-awake targets ({len(urls)}):")
    for i, url in enumerate(urls, start=1):
        print(f"  {i}. {url}")

    failures: list[tuple[str, str]] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            for index, url in enumerate(urls, start=1):
                print(f"\n=== [{index}/{len(urls)}] {url} ===")
                context = browser.new_context(viewport={"width": 1280, "height": 800})
                page = context.new_page()
                try:
                    _wake_one(page, url, hold)
                    print(f"=== [{index}/{len(urls)}] PASS ===")
                except Exception as exc:
                    msg = str(exc) or exc.__class__.__name__
                    print(f"=== [{index}/{len(urls)}] FAIL — {msg} ===", file=sys.stderr)
                    failures.append((url, msg))
                finally:
                    context.close()
        finally:
            browser.close()

    print("\n--- summary ---")
    for url in urls:
        status = "FAIL" if any(u == url for u, _ in failures) else "PASS"
        print(f"  {status}: {url}")

    if failures:
        print(f"\n{len(failures)}/{len(urls)} target(s) failed.", file=sys.stderr)
        return 1

    print(f"\nAll {len(urls)} target(s) OK.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
