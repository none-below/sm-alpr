#!/usr/bin/env python3
"""
Screenshot the main site pages for PR preview.

Serves docs/ locally and captures full-page screenshots of each page
using Playwright. Outputs PNGs to a specified directory.

Usage:
  uv run python scripts/screenshot_pages.py --out /tmp/screenshots
"""

import argparse
import http.server
import threading
from pathlib import Path

DOCS_DIR = Path("docs")
PAGES = [
    ("index.html", "index", {"width": 800, "height": 600}),
    # Map is 100vh so full_page won't extend it — use a tall viewport
    ("sharing_map.html", "sharing_map", {"width": 1280, "height": 1800}),
    # Per-agency report renders client-side from report_data.json.
    # SMPD is the project's canonical subject so it's the natural
    # example for PR previews.
    ("report.html?agency=san-mateo-ca-pd", "report_san-mateo-ca-pd", {"width": 1000, "height": 1400}),
    ("dashboard.html", "dashboard", {"width": 1000, "height": 1100}),
]


def serve_docs(port: int) -> http.server.HTTPServer:
    """Start a background HTTP server for docs/."""
    handler = http.server.SimpleHTTPRequestHandler
    server = http.server.HTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def main():
    parser = argparse.ArgumentParser(description="Screenshot site pages")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8791)
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)

    # Serve from docs/ so relative asset paths work
    import os
    os.chdir(DOCS_DIR)
    server = serve_docs(args.port)
    base = f"http://127.0.0.1:{args.port}"

    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for filename, slug, viewport in PAGES:
                page = browser.new_page(viewport=viewport)
                page.goto(f"{base}/{filename}", wait_until="networkidle")
                # Give map tiles a moment to render
                if "map" in slug:
                    page.wait_for_timeout(2000)
                # Chromium doesn't paint a cross-origin iframe (the landing
                # page's YouTube player) until it has been on screen, so a
                # full-page capture would show an empty box. Bring each one
                # into view and give it a moment to draw.
                iframes = page.locator("iframe")
                for i in range(iframes.count()):
                    iframes.nth(i).scroll_into_view_if_needed()
                if iframes.count():
                    page.wait_for_timeout(2000)
                out_path = args.out / f"{slug}.png"
                page.screenshot(path=str(out_path), full_page=True)
                print(f"Captured {out_path}")
                page.close()
            browser.close()
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
