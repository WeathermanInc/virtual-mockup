#!/usr/bin/env python3
"""Wake a Streamlit Community Cloud app with a real Chromium session.

Plain HTTP hits only the static shell. Community Cloud wakes the Python
process when a browser loads the page, runs JS, and (if needed) clicks the
hibernation prompt. Set ``STREAMLIT_APP_URL`` to the live app URL.
"""

from __future__ import annotations

import os
import sys
import time

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

# Default matches the live Weatherman Virtual Mockup Community Cloud URL.
_DEFAULT_URL = "https://virtual-mockup-85kxgyfvpa82a669bqjuqg.streamlit.app/"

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


def _app_url() -> str:
    raw = (os.environ.get("STREAMLIT_APP_URL") or _DEFAULT_URL).strip()
    if not raw:
        raise SystemExit("STREAMLIT_APP_URL is empty")
    return raw.rstrip("/") + "/"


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
        print(f"Hibernation UI detected — clicking: {label!r}")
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
            print("Main Streamlit app frame is attached.")
            return
        except Exception as exc:
            last_err = exc
        # Fallback: top-level stApp (some Cloud shells mount without iframe).
        try:
            page.locator("[data-testid='stApp']").first.wait_for(
                state="attached", timeout=3_000
            )
            if not _page_looks_asleep(page):
                print("Main Streamlit app root is attached (no iframe).")
                return
        except Exception as exc:
            last_err = exc
        time.sleep(2)
    raise RuntimeError(
        f"Streamlit app frame did not become ready within {timeout_ms}ms"
        + (f" ({last_err})" if last_err else "")
    )


def main() -> int:
    url = _app_url()
    hold = _hold_seconds()
    print(f"Opening {url}")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=180_000)
            # Allow the sleep shell / wake CTA to paint.
            time.sleep(5)

            if _page_looks_asleep(page):
                print("App appears hibernated / sleeping.")
                if not _click_wake_if_needed(page):
                    print(
                        "Sleep hints present but no wake button matched; "
                        "waiting for auto-wake…",
                        file=sys.stderr,
                    )
            else:
                print("No hibernation prompt detected.")

            _wait_for_app_frame(page)
            print(f"Holding session open for {hold}s")
            time.sleep(hold)

            if _page_looks_asleep(page):
                print("WARNING: sleep UI still visible after hold.", file=sys.stderr)
                return 1

            title = page.title()
            print(f"OK — page title={title!r}")
            return 0
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
