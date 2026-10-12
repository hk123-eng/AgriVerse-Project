"""Account, access-level and officer flows in a real browser against a real server.
The five main functions are covered in test_five_functions.py."""
from playwright.sync_api import expect

import images
from helpers import add_land, create_officer, login, mark_verified, register

PAGES = ["start", "home", "records", "account", "disease", "soil", "weather", "crops", "profit", "market", "admin"]
VERIFIED_PAGES = ["cycles", "equipment", "inputs", "storage", "schemes", "complaints"]


def test_every_page_has_markup_and_no_js_errors(page, server):
    for pid in PAGES:
        page.goto(f"{server['base']}/#/{pid}")
        expect(page.locator(f"#page-{pid}")).to_be_visible()
        # mobile layout: no horizontal page scroll
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), pid
    for pid in VERIFIED_PAGES:  # a guest sees the "for verified farmers" screen instead
        page.goto(f"{server['base']}/#/{pid}")
        expect(page.locator("#page-locked")).to_be_visible()
        expect(page.locator(f"#page-{pid}")).to_be_hidden()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), pid
    assert page.js_errors == [], page.js_errors


def test_register_add_land_and_session_survives_reload(page, server):
    register(page, server["base"])
    add_land(page, server["base"])
    page.reload()
    page.goto(f"{server['base']}/#/account")
    expect(page.locator("#profile-dashboard")).to_be_visible()
    expect(page.locator("#lands-container")).to_contain_text("East plot")
    # the land is offered (under "More options") in the plant check
    page.goto(f"{server['base']}/#/disease")
    expect(page.locator("#disease-land")).to_contain_text("East plot")


def test_register_validation_messages(page, server):
    page.goto(f"{server['base']}/#/account")
    page.get_by_role("tab", name="Register").click()
    page.locator("#register-form button[type=submit]").click()
    expect(page.locator("#register-error")).to_contain_text("Please fill in")


def test_profit_is_under_more_and_shows_ranges(page, server):
    page.goto(f"{server['base']}/#/home")
    page.click("#more-btn")
    page.locator('#sheet-nav [data-nav="profit"]').click()
    expect(page.locator("#page-profit")).to_be_visible()
    page.select_option("#exp-crop", "wheat")
    page.fill("#exp-area", "2")
    page.fill("#exp-seed", "4000")
    page.click("#expense-btn")
    expect(page.locator("#expense-results")).to_contain_text("MSP")
    expect(page.locator("#expense-results")).to_contain_text("Ranges, not predictions")


def test_complaint_flow_with_server_side_admin(page, browser, server):
    username = register(page, server["base"], district="Wardha")
    mark_verified(server, username)
    page.reload()
    page.goto(f"{server['base']}/#/complaints")
    page.select_option("#complaint-category", "water")
    page.fill("#complaint-subject", "Canal water not released")
    page.fill("#complaint-description", "The canal has been dry for two weeks during sowing.")
    page.locator("#complaint-form button[type=submit]").click()
    expect(page.locator("#my-complaints-container")).to_contain_text("Canal water not released")

    create_officer(server, "officer_wardha", "Wardha", "9123400001", "wardha-officer-2026")
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    ctx.add_init_script("try { localStorage.setItem('agriverse.guideDone', '1'); } catch (e) {}")
    officer = ctx.new_page()
    login(officer, server["base"], "officer_wardha", "wardha-officer-2026")
    expect(officer.locator("#admin-dashboard")).to_be_visible()
    expect(officer.locator("#admin-complaints-container")).to_contain_text("Canal water not released")
    officer.locator("[data-resolve]").first.click()
    officer.fill("#resolve-response", "Canal release scheduled for Monday.")
    officer.locator("#resolve-form button[type=submit]").click()
    expect(officer.locator("#admin-resolved-complaints")).to_have_text("1")
    ctx.close()

    page.reload()
    page.goto(f"{server['base']}/#/complaints")
    expect(page.locator("#my-complaints-container")).to_contain_text("Canal release scheduled for Monday.")


def test_farmer_cannot_open_officer_dashboard(page, server):
    register(page, server["base"])
    page.goto(f"{server['base']}/#/admin")
    expect(page.locator("#admin-auth-section")).to_be_visible()
    expect(page.locator("#admin-dashboard")).to_be_hidden()


def test_storage_and_inputs(page, server):
    username = register(page, server["base"])
    mark_verified(server, username)
    page.reload()
    page.goto(f"{server['base']}/#/storage")
    page.select_option("#lot-crop", "onion")
    page.fill("#lot-qty", "800")
    page.fill("#lot-location", "Home store")
    page.locator("#storage-form button[type=submit]").click()
    expect(page.locator("#storage-list")).to_contain_text("800 kg")
    page.goto(f"{server['base']}/#/inputs")
    page.locator("[data-product]").first.fill("2")
    page.locator("#order-form button[type=submit]").click()
    expect(page.locator("#orders-list")).to_contain_text("none - this is an order request only")


# ------------------------------------------------------------------ three ways to use AgriVerse

def test_entry_guest_path(page, server):
    base = server["base"]
    page.goto(f"{base}/")
    expect(page.locator("#page-start")).to_be_visible()
    for sel in ("#entry-farmer", "#entry-home", "#entry-guest"):
        box = page.locator(sel).bounding_box()
        assert box["height"] >= 80 and box["width"] >= 300, (sel, box)  # big, thumb-friendly buttons
    expect(page.locator("#start-language")).to_be_visible()
    page.select_option("#start-language", "hi")
    expect(page.locator("#entry-guest strong")).to_have_text("बस आज़माएँ")
    page.select_option("#start-language", "en")
    expect(page.locator("#entry-guest strong")).to_have_text("Just try it")

    page.click("#entry-guest")
    expect(page.locator("#page-home")).to_be_visible()
    expect(page.locator(".tile")).to_have_count(5)
    page.click("#more-btn")
    assert page.locator('#sheet-nav [data-nav="cycles"]').count() == 0  # verified-only pages not in a guest menu
    page.click("#more-close")

    # a core function works without an account, and its result is kept on this device only
    page.goto(f"{base}/#/soil/values")
    page.fill("#soil-ph", "6.8")
    page.fill("#soil-nitrogen", "180")
    page.click("#soil-analyze-btn")
    expect(page.locator("#soil-analysis .result-card")).to_be_visible()
    page.goto(f"{base}/#/records")
    expect(page.locator("#home-device-history")).to_contain_text("Soil check")
    expect(page.locator("#home-device-history")).to_contain_text("not on the AgriVerse server")
    page.click("#device-history-clear")
    expect(page.locator("#home-device-history")).to_be_hidden()

    page.goto(f"{base}/#/cycles")
    expect(page.locator("#page-locked")).to_be_visible()
    expect(page.locator("#locked-actions")).to_contain_text("Create a farmer account")
    expect(page.locator("#page-locked")).to_contain_text("not proof of land ownership")
    # the choice is remembered: the bare URL does not show the entry screen again
    page.goto(f"{base}/")
    expect(page.locator("#page-home")).to_be_visible()
    assert page.js_errors == [], page.js_errors


def test_entry_home_grower_path(page, server):
    base = server["base"]
    page.goto(f"{base}/")
    page.click("#entry-home")
    expect(page.locator("#register-form")).to_be_visible()
    expect(page.locator("#reg-type-home")).to_be_checked()
    register(page, base, open_form=False)
    page.goto(f"{base}/#/account")
    expect(page.locator("#farmer-account-type")).to_have_text("Home grower")
    expect(page.locator("#verification-section")).to_be_hidden()
    page.click("#toggle-land-form")
    expect(page.locator("#land-plot")).to_have_value("garden")

    page.goto(f"{base}/#/disease")
    expect(page.locator("#disease-home-note")).to_be_visible()
    expect(page.locator("#disease-home-note")).to_contain_text("lawn grass")
    expect(page.locator("#supported-crops")).not_to_have_text("loading...")

    # treatment order for home growers: organic and cultural first, chemical last, stronger safety note
    order = page.evaluate("""async () => {
      const m = await import('/js/pages/disease.js');
      const t = { status: 'diseased', condition: 'Early blight', pathogen_type: 'fungus', pathogen: 'Alternaria solani',
        control_type: 'Fungicide if spreading', active_ingredient_classes: ['A'], organic: ['B'], cultural: ['C'], prevention: ['D'],
        safety: ['Wear gloves'], confirm: 'Confirm locally' };
      m.renderResult({ status: 'diseased', prediction: { crop: 'Tomato', condition: 'Early blight', confidence: 0.9 },
        uncertainty: { level: 'high', message: 'ok' }, severity: { level: 'Mild', affectedAreaPercent: 5 }, health: { score: 70 },
        explainability: {}, treatment: t, top_predictions: [], modelInfo: {} }, '', '#disease-results');
      return [...document.querySelectorAll('#disease-results [data-treatment]')].map((e) => e.dataset.treatment);
    }""")
    assert order == ["organic", "cultural", "prevention", "chemical"], order
    expect(page.locator("#home-safety-note")).to_contain_text("labelled for home-garden use")
    # the compact safety line on the card is the home version, and the first next step is an organic option
    expect(page.locator("#disease-results .safety-line")).to_contain_text("home gardens")
    expect(page.locator("#disease-results .result-next")).to_contain_text("B")

    page.goto(f"{base}/#/storage")
    expect(page.locator("#page-locked")).to_be_visible()
    expect(page.locator("#locked-message")).to_contain_text("home grower")
    assert page.js_errors == [], page.js_errors


def test_entry_farmer_path_verified_by_officer(page, browser, server, tmp_path):
    base = server["base"]
    page.goto(f"{base}/")
    page.click("#entry-farmer")
    expect(page.locator("#reg-type-farmer")).to_be_checked()
    register(page, base, district="Latur", open_form=False)

    page.goto(f"{base}/#/cycles")
    expect(page.locator("#page-locked")).to_be_visible()
    expect(page.locator("#locked-actions")).to_contain_text("Go to verification")

    page.goto(f"{base}/#/account")
    expect(page.locator("#verification-section")).to_be_visible()
    expect(page.locator("#verification-section")).to_contain_text("not proof of land ownership")
    card = tmp_path / "soil_card.pdf"
    card.write_bytes(images.make_pdf(images.SOIL_CARD_LINES))
    page.set_input_files("#verify-file", str(card))
    page.click("#verify-read-btn")
    expect(page.locator("#verify-nitrogen")).to_have_value("212")
    page.click("#verify-submit-btn")
    expect(page.locator("#verification-status")).to_contain_text("Waiting for review")
    expect(page.locator("#farmer-verification")).to_contain_text("Waiting for officer review")
    page.goto(f"{base}/#/complaints")
    expect(page.locator("#locked-message")).to_contain_text("waiting for review")

    # an officer of ANOTHER district does not see the request
    create_officer(server, "officer_beed_e2e", "Beed", "9123400011", "beed-officer-2026")
    create_officer(server, "officer_latur_e2e", "Latur", "9123400012", "latur-officer-2026")
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    ctx.add_init_script("try { localStorage.setItem('agriverse.guideDone', '1'); } catch (e) {}")
    officer = ctx.new_page()
    login(officer, base, "officer_beed_e2e", "beed-officer-2026")
    expect(officer.locator("#admin-dashboard")).to_be_visible()
    expect(officer.locator("#admin-verification-container")).to_contain_text("No verification requests waiting")
    officer.locator("#logout-btn").evaluate("b => b.click()")
    login(officer, base, "officer_latur_e2e", "latur-officer-2026")
    expect(officer.locator("#admin-verification-container")).to_contain_text("E2E Farmer")
    expect(officer.locator("#admin-verification-container")).to_contain_text("212")
    officer.locator("[data-decide=approve]").first.click()
    expect(officer.locator("#admin-verification-container")).to_contain_text("No verification requests waiting")
    ctx.close()

    page.reload()
    page.goto(f"{base}/#/account")
    expect(page.locator("#verification-status")).to_contain_text("Verified")
    page.goto(f"{base}/#/cycles")
    expect(page.locator("#page-cycles")).to_be_visible()
    expect(page.locator("#cycle-form")).to_be_visible()
    page.click("#more-btn")
    assert page.locator('#sheet-nav [data-nav="cycles"]').count() == 1
    assert page.js_errors == [], page.js_errors
