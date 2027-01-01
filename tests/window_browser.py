import time, os, base64
from pathlib import Path
from playwright.sync_api import sync_playwright
from PIL import Image

url = Path("showcase/js/index.html").resolve().as_uri()
out = Path("showcase/evidence")
with sync_playwright() as p:
    b = p.chromium.launch(
        headless=False,
        args=["--disable-background-networking", "--disable-sync", "--no-first-run"],
    )
    page = b.new_page(viewport={"width": 960, "height": 800}, device_scale_factor=1)
    page.route(
        "**/*",
        lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort(),
    )
    page.on("pageerror", lambda ex: print("ERROR", ex, flush=True))
    page.on("console", lambda msg: print("console", msg.text[:150]))
    page.goto(url + "?pause=60&trace")
    t = time.monotonic()
    page.keyboard.press("Shift")
    page.wait_for_function(
        'document.querySelector("canvas").dataset.frame==60', timeout=45000
    )
    print("headed", b.version, "frame 60 elapsed", round(time.monotonic() - t, 2))
    (out / "js.png").write_bytes(
        base64.b64decode(
            page.locator("canvas").evaluate('c=>c.toDataURL().split(",")[1]')
        )
    )
    page.screenshot(path=str(out / "browser.png"))
    page.goto(url + "?trace")
    page.wait_for_timeout(1270)
    page.keyboard.down("ArrowLeft")
    page.wait_for_timeout(340)
    page.keyboard.up("ArrowLeft")
    page.mouse.move(750, 535)
    page.mouse.down()
    page.wait_for_timeout(380)
    page.mouse.up()
    page.keyboard.press("p")
    page.wait_for_timeout(220)
    page.screenshot(path=str(out / "browser-input.png"))
    page.keyboard.press("r")
    page.wait_for_timeout(180)
    page.close()
    b.close()
