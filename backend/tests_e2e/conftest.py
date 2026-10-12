"""
Browser end-to-end tests (Playwright). They start a real uvicorn server on a
temporary database and drive the real frontend.

    python -m pytest tests_e2e            (from backend/)

Browser: uses an installed Chrome/Edge if available (no download needed);
otherwise run `python -m playwright install chromium` once.
Set E2E_HEADED=1 to watch the browser.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND / "tests"))  # reuse synthetic test images


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def server():
    tmp = Path(tempfile.mkdtemp(prefix="agriverse-e2e-"))
    port = _free_port()
    env = {
        **os.environ, "APP_ENV": "test", "DATABASE_URL": f"sqlite:///{(tmp / 'e2e.db').as_posix()}",
        "UPLOAD_DIR": str(tmp / "uploads"), "OFFLINE_MODE": "1", "HF_HUB_OFFLINE": "1",
        "CORS_ORIGINS": f"http://127.0.0.1:{port}",
        # every browser test talks to the server from 127.0.0.1; keep the guest limit on but out of the way
        "GUEST_RATE_LIMIT_PER_MINUTE": "1000", "GUEST_UPLOAD_LIMIT_PER_HOUR": "1000",
    }
    log = open(tmp / "server.log", "wb")  # a file, not a pipe: an unread pipe fills up and freezes the server
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                            cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.5)
    else:
        proc.kill()
        log.close()
        raise RuntimeError((tmp / "server.log").read_text(errors="replace"))
    yield {"base": base, "env": env, "tmp": tmp}
    proc.terminate()
    proc.wait(timeout=10)
    log.close()


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright
    headless = os.environ.get("E2E_HEADED") != "1"
    with sync_playwright() as p:
        b = None
        for channel in ("msedge", "chrome", None):
            try:
                b = p.chromium.launch(channel=channel, headless=headless) if channel else p.chromium.launch(headless=headless)
                break
            except Exception:
                continue
        if b is None:
            pytest.skip("No Chromium-based browser available - run `python -m playwright install chromium`")
        yield b
        b.close()


@pytest.fixture
def page(browser, server):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1, is_mobile=True, has_touch=True)
    # The first-time guide is covered by its own test (fresh_page); here it would cover the screen.
    ctx.add_init_script("try { localStorage.setItem('agriverse.guideDone', '1'); } catch (e) {}")
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    pg.js_errors = errors
    yield pg
    ctx.close()


@pytest.fixture
def fresh_page(browser, server):
    """A first-time visitor: nothing in localStorage (the guide is shown)."""
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.js_errors = errors
    yield pg
    ctx.close()
