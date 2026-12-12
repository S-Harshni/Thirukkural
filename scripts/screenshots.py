"""Screenshots at 375/768/1280 px and a console-error check over the main journeys.

    python scripts/screenshots.py http://127.0.0.1:5000 docs/screenshots
"""
import sys
import uuid
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:5000"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/screenshots")
VIEWPORTS = {"mobile": (375, 812), "tablet": (768, 1024), "desktop": (1280, 860)}
PAGES = {"home": "/", "chapter": "/chapter/79", "book": "/paal/2", "ask": "/ask?q=Why+should+we+control+anger%3F",
         "ask-tamil": "/ask?q=%E0%AE%A8%E0%AE%9F%E0%AF%8D%E0%AE%AA%E0%AF%81", "settings": "/settings", "login": "/login"}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for vp, (w, h) in VIEWPORTS.items():
            page = browser.new_page(viewport={"width": w, "height": h}, color_scheme="dark")
            page.on("console", lambda m, vp=vp: m.type == "error" and errors.append(f"[{vp}] {m.text}"))
            page.on("pageerror", lambda e, vp=vp: errors.append(f"[{vp}] {e}"))
            for name, path in PAGES.items():
                page.goto(BASE + path, wait_until="networkidle")
                if name in ("home", "chapter", "ask") or vp == "desktop":
                    page.screenshot(path=str(OUT / f"{name}-{vp}.png"), full_page=(vp != "desktop" and name == "home"))
                if page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"):
                    errors.append(f"[{vp}] horizontal overflow on {path}")
            page.close()

        # Journey: sign up, change a setting, listen to a couplet, sign out.
        page = browser.new_page(viewport={"width": 1280, "height": 860}, color_scheme="dark")
        page.on("console", lambda m: m.type == "error" and errors.append(f"[journey] {m.text}"))
        page.goto(BASE + "/signup")
        page.fill("#email", f"shot-{uuid.uuid4().hex[:8]}@example.com")
        page.fill("#password", "kural-1330")
        page.fill("#confirm", "kural-1330")
        page.click("main button[type=submit]")
        assert "Your account is ready" in page.content()
        page.goto(BASE + "/settings")
        page.select_option("#commentator", "salaman_papa")
        page.click("text=Save settings")
        assert "Settings saved" in page.content()
        page.goto(BASE + "/chapter/79")
        page.click("[data-play-kural='781']")
        for _ in range(60):  # wait up to 30 s for gTTS (wait_for_function needs eval, which the CSP forbids)
            if page.get_attribute("#player", "data-state") != "loading":
                break
            page.wait_for_timeout(500)
        state = page.get_attribute("#player", "data-state")
        print("narration state:", state, "|", page.text_content("#player-status"))
        if state == "playing":
            page.wait_for_timeout(1800)
            page.screenshot(path=str(OUT / "narration-desktop.png"))
        page.click("summary.pill")
        page.click("text=Sign out")
        assert "Sign in" in page.content()
        browser.close()
    print("\n".join(errors) or "no console errors, no horizontal overflow")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
