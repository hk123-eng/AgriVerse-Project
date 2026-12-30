"""Shared helpers for the browser tests."""
import itertools
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import expect

BACKEND = Path(__file__).resolve().parent.parent
_n = itertools.count(1)


def register(page, base, district="Pune", account_type="farmer", open_form=True):
    n = next(_n)
    username = f"e2e_user_{n}_{os.getpid()}"
    if open_form:
        page.goto(f"{base}/#/account")
        page.get_by_role("tab", name="Register").click()
        page.check("#reg-type-home" if account_type == "home_grower" else "#reg-type-farmer")
    page.fill("#reg-name", "E2E Farmer")
    page.fill("#reg-phone", f"9{(os.getpid() % 10000):04d}{n:05d}")
    page.fill("#reg-username", username)
    page.fill("#reg-password", "fieldtest123")
    page.fill("#reg-confirm-password", "fieldtest123")
    page.select_option("#reg-state", "Maharashtra")
    page.fill("#reg-district", district)
    page.locator("#register-form button[type=submit]").click()
    expect(page.locator("#page-home")).to_be_visible()
    page.wait_for_function("Boolean(localStorage.getItem('agriverse.token'))")
    return username


def add_land(page, base, name="East plot", soil="black", irrigation="drip"):
    page.goto(f"{base}/#/account")
    page.click("#toggle-land-form")
    page.fill("#land-name", name)
    page.fill("#land-location", "Pune")
    page.fill("#land-area", "1.5")
    page.select_option("#land-soil", soil)
    page.select_option("#land-irrigation", irrigation)
    page.locator("#land-form button[type=submit]").click()
    expect(page.locator("#lands-container")).to_contain_text(name)


def mark_verified(server, username):
    """Test shortcut for flows ABOUT verified-only features (complaints, storage, inputs).
    The real card upload + officer approval is covered by test_entry_farmer_path_verified_by_officer."""
    db = server["env"]["DATABASE_URL"].replace("sqlite:///", "")
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE farmers SET verification_status='verified' WHERE username=?", (username,))


def create_officer(server, username, district, phone, password):
    env = {**server["env"], "ADMIN_PASSWORD": password}
    subprocess.run([sys.executable, "-m", "app.cli", "create-admin", "--username", username, "--name", f"{district} Officer",
                    "--phone", phone, "--district", district], cwd=BACKEND, env=env, check=True, capture_output=True)


def login(page, base, username, password):
    page.goto(f"{base}/#/account")
    page.fill("#login-username", username)
    page.fill("#login-password", password)
    page.locator("#login-form button[type=submit]").click()


def open_details(page, scope):
    """Open the "See more details" fold of the result card inside `scope`."""
    page.locator(f"{scope} details.result-details > summary").first.click()


def real_leaf() -> Path | None:
    cache = BACKEND / "ml_training" / "data" / "cache" / "BrandonFors__Plant-Diseases-PlantVillage-Dataset" / "images"
    files = sorted(cache.glob("*.img"))[:1] if cache.exists() else []
    return files[0] if files else None


def model_available() -> bool:
    """True only if the whole model is cached. The config alone is not enough: tests/test_disease.py downloads just that."""
    name = "linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification"
    try:
        from transformers import AutoImageProcessor, AutoModelForImageClassification
        AutoImageProcessor.from_pretrained(name, local_files_only=True)
        AutoModelForImageClassification.from_pretrained(name, local_files_only=True)
        return True
    except Exception:
        return False
