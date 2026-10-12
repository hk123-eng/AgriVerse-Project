"""The simplified app: five functions, one question per screen, result cards, help, guide, accessibility."""
import json

import pytest
from playwright.sync_api import expect

import images
from helpers import add_land, model_available, open_details, real_leaf, register

# ------------------------------------------------------------------ accessibility probe (run in the page)
# Text >= 16px; tap targets >= 44px high (inline text links excepted, as in WCAG 2.5.8);
# text contrast >= 4.5:1 (>= 3:1 for large text). Hidden content (closed details, hidden pages) is skipped.
A11Y_JS = """() => {
  const visible = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && !el.closest('.visually-hidden'); };
  const rgb = (c) => (c.match(/[\\d.]+/g) || []).map(Number);
  const lum = ([r, g, b]) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const bgOf = (el) => { for (let e = el; e; e = e.parentElement) { const c = rgb(getComputedStyle(e).backgroundColor);
    if (c.length === 3 || (c.length === 4 && c[3] > 0.5)) return c.slice(0, 3); } return [255, 255, 255]; };
  const out = { small: [], tap: [], contrast: [] };
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  while (walker.nextNode()) {
    const el = walker.currentNode.parentElement;
    if (!el || seen.has(el) || !walker.currentNode.textContent.trim() || !visible(el)) continue;
    if (el.closest('svg, script, style, option, dialog:not([open]), .sheet:not(.open)')) continue;
    seen.add(el);
    const s = getComputedStyle(el); const size = parseFloat(s.fontSize);
    if (size < 16) out.small.push(`${el.tagName}.${el.className}: ${size}px "${el.textContent.trim().slice(0, 30)}"`);
    if (el.closest('[disabled]')) continue;
    const L1 = lum(rgb(s.color)); const L2 = lum(bgOf(el)); const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    const large = size >= 24 || (size >= 18.66 && Number(s.fontWeight) >= 700);
    if (ratio < (large ? 3 : 4.5)) out.contrast.push(`${el.tagName}.${el.className}: ${ratio.toFixed(2)} "${el.textContent.trim().slice(0, 30)}"`);
  }
  for (const el of document.querySelectorAll('a, button, select, input, textarea, summary')) {
    if (!visible(el) || el.closest('dialog:not([open]), .sheet:not(.open)')) continue;
    const s = getComputedStyle(el);
    if (s.display === 'inline') continue;  // links inside a sentence
    if ((el.type === 'checkbox' || el.type === 'radio') && el.closest('label') && el.closest('label').getBoundingClientRect().height >= 44) continue;
    const r = el.getBoundingClientRect();
    if (r.bottom <= 0 || r.right <= 0) continue;  // off-screen until focused (skip link)
    if (r.height < 44 || r.width < 44) out.tap.push(`${el.tagName}#${el.id}.${el.className}: ${Math.round(r.width)}x${Math.round(r.height)}`);
  }
  return out;
}"""


def check_a11y(page, where):
    r = page.evaluate(A11Y_JS)
    assert r == {"small": [], "tap": [], "contrast": []}, (where, r)


def result_card_ok(page, scope):
    """Every result card: a one-sentence verdict with an icon (never colour alone), at most two 'next' lines,
    honesty badges that stay visible, and everything else behind "See more details"."""
    card = page.locator(f"{scope} .result-card").first
    expect(card.locator(".result-verdict svg")).to_have_count(1)
    expect(card.locator(".result-verdict strong")).not_to_be_empty()
    assert card.locator(".result-next p:not(.result-next-label)").count() <= 2
    expect(card.locator("details.result-details")).to_have_count(1)
    assert card.locator("details.result-details").get_attribute("open") is None  # details closed by default


def weather_report_json() -> str:
    """A real backend report built from a synthetic Open-Meteo forecast (the test server runs offline)."""
    from app.services import weather
    days = [f"2026-10-{12 + i:02d}" for i in range(7)]
    raw = {
        "current": {"time": "2026-10-12T09:00", "temperature_2m": 28, "relative_humidity_2m": 60, "apparent_temperature": 29,
                    "precipitation": 0, "weather_code": 1, "wind_speed_10m": 6},
        "hourly": {"temperature_2m": [22] * 168, "relative_humidity_2m": [60] * 168, "precipitation": [0] * 168},
        "daily": {"time": days, "weather_code": [1] * 7, "temperature_2m_max": [30] * 7, "temperature_2m_min": [20] * 7,
                  "precipitation_sum": [0, 0, 70, 0, 0, 0, 0], "precipitation_probability_max": [10] * 7,
                  "wind_speed_10m_max": [8] * 7, "wind_gusts_10m_max": [15] * 7, "relative_humidity_2m_mean": [60] * 7,
                  "et0_fao_evapotranspiration": [5] * 7},
    }
    return json.dumps(weather.build_report(raw, "Nashik, Maharashtra, India"))


# ------------------------------------------------------------------ 1. Check my plant

def test_plant_check_steps_and_friendly_rejection(page, server, tmp_path):
    base = server["base"]
    page.goto(f"{base}/#/home")
    page.click("#tile-plant")
    expect(page.locator("#disease-step-hint")).to_have_text("Step 1 of 3")
    check_a11y(page, "plant photo step")
    f = tmp_path / "noise.png"
    f.write_bytes(images.to_bytes(images.noise(), "PNG"))
    page.set_input_files("#file-input", str(f))
    expect(page.locator("#disease-step-hint")).to_have_text("Step 2 of 3")
    expect(page.locator("#disease-crop")).to_have_value("")  # "Not sure" by default
    expect(page.locator("#disease-crop option:checked")).to_have_text("Not sure")
    expect(page.locator("#disease-stage")).to_be_hidden()  # growth stage is under "More options"
    check_a11y(page, "plant crop step")
    page.click("#analyze-btn")
    expect(page.locator("#disease-step-hint")).to_have_text("Step 3 of 3")
    expect(page.locator("#disease-results .result-verdict")).to_contain_text("This photo could not be checked")
    tips = page.locator("#disease-results .tips li")
    assert 1 <= tips.count() <= 3
    result_card_ok(page, "#disease-results")
    check_a11y(page, "plant rejected result")
    # Back always goes to the previous step
    page.click("#back-btn")
    expect(page.locator("#disease-step-hint")).to_have_text("Step 2 of 3")
    page.click("#back-btn")
    expect(page.locator("#disease-step-hint")).to_have_text("Step 1 of 3")
    page.click("#back-btn")
    expect(page.locator("#page-home")).to_be_visible()
    assert page.js_errors == [], page.js_errors


@pytest.mark.skipif(not model_available(), reason="disease model not cached locally")
def test_plant_check_with_model_prefills_profile_and_saves(page, server, tmp_path):
    base = server["base"]
    register(page, base)
    add_land(page, base, name="Tomato plot")
    real = real_leaf()
    f = tmp_path / "leaf.jpg"
    f.write_bytes(real.read_bytes() if real else images.to_bytes(images.leaf()))
    page.goto(f"{base}/#/disease")
    page.set_input_files("#file-input", str(f))
    page.locator("#disease-form details.more-options > summary").click()
    expect(page.locator("#disease-land")).not_to_have_value("")  # filled from the saved profile
    page.click("#analyze-btn")
    results = page.locator("#disease-results")
    expect(results.locator(".result-card")).to_be_visible(timeout=60000)
    result_card_ok(page, "#disease-results")
    expect(results).to_contain_text("Computer guess")  # honesty badge stays visible
    text = results.locator(".result-verdict").inner_text()
    if "could not tell" not in text:
        expect(results.locator(".sure")).to_contain_text("How sure we are")
        open_details(page, "#disease-results")
        expect(results).to_contain_text("Where the problem is")
    expect(results).to_contain_text("Saved to your plant checks")
    page.click("#more-btn")
    page.get_by_role("link", name="My plant checks").click()
    expect(page.locator("#history-list .thumb")).to_have_count(1)
    page.locator("#history-list .thumb").first.click()
    expect(page.locator("#history-detail .result-card")).to_be_visible()


# ------------------------------------------------------------------ 2. Soil and fertilizer

def test_soil_upload_report_then_fertilizer_plan(page, server, tmp_path):
    base = server["base"]
    page.goto(f"{base}/#/soil")
    expect(page.locator("#soil-upload-label")).to_be_visible()
    box = page.locator("#soil-upload-label").bounding_box()
    assert box["height"] >= 88, box  # one big "Upload soil report" button
    expect(page.locator("#soil-manual-link")).to_have_text("Enter values yourself")
    check_a11y(page, "soil start")
    card = tmp_path / "card.pdf"
    card.write_bytes(images.make_pdf(images.SOIL_CARD_LINES))
    page.set_input_files("#soil-file", str(card))
    expect(page.locator("#soil-step-hint")).to_have_text("Step 2 of 3")
    expect(page.locator("#soil-nitrogen")).to_have_value("212")
    expect(page.locator("#soil-extract-note")).to_contain_text("read once and discarded")  # guest: nothing stored
    page.click("#soil-analyze-btn")
    expect(page.locator("#soil-step-hint")).to_have_text("Step 3 of 3")
    expect(page.locator("#soil-analysis .result-verdict")).to_contain_text("Your soil is low in")
    result_card_ok(page, "#soil-analysis")
    page.select_option("#fert-crop", "wheat")
    page.click("#fert-btn")
    plan = page.locator("#fertilizer-results")
    expect(plan.locator(".result-verdict")).to_have_text("Fertilizer plan for Wheat.")
    expect(plan.locator(".safety-line")).to_contain_text("Krishi Vigyan Kendra")  # one fixed safety line
    result_card_ok(page, "#fertilizer-results")
    check_a11y(page, "soil result + fertilizer")
    # a badge opens a short explanation
    plan.locator("[data-basis=rule]").click()
    expect(page.locator("#basis-dialog")).to_be_visible()
    expect(page.locator("#basis-text")).to_contain_text("fixed rules")
    page.keyboard.press("Escape")
    open_details(page, "#fertilizer-results")
    expect(plan).to_contain_text("Zinc")
    assert page.js_errors == [], page.js_errors


def test_soil_values_typed_by_hand(page, server):
    base = server["base"]
    page.goto(f"{base}/#/soil")
    page.click("#soil-manual-link")
    expect(page.locator("#soil-step-hint")).to_have_text("Step 2 of 3")
    expect(page.locator("#soil-zinc")).to_be_hidden()  # rarer values are under "More values"
    page.fill("#soil-ph", "7.9")
    page.fill("#soil-nitrogen", "210")
    page.locator("#soil-values-form details.more-options > summary").first.click()
    page.fill("#soil-zinc", "0.4")
    page.click("#soil-analyze-btn")
    expect(page.locator("#soil-analysis .result-verdict")).to_contain_text("Zinc")
    # the fertilizer crop is remembered for next time
    page.select_option("#fert-crop", "wheat")
    page.click("#fert-btn")
    expect(page.locator("#fertilizer-results .result-verdict")).to_contain_text("Wheat")
    page.reload()
    page.goto(f"{base}/#/soil/values")
    page.fill("#soil-ph", "6.5")
    page.click("#soil-analyze-btn")
    expect(page.locator("#fert-crop")).to_have_value("wheat")


# ------------------------------------------------------------------ 3. Weather

def test_weather_answer_first_details_on_tap(page, server):
    base = server["base"]
    body = weather_report_json()
    page.route("**/api/v1/weather/report**", lambda route: route.fulfill(status=200, content_type="application/json", body=body))
    page.goto(f"{base}/#/weather")
    expect(page.locator("#weather-form")).to_be_visible()  # no place known yet: one question
    check_a11y(page, "weather place")
    page.fill("#weather-city", "Nashik")
    page.click("#weather-btn")
    res = page.locator("#weather-results")
    expect(res.locator(".result-verdict")).to_contain_text("Heavy rain expected on")
    expect(res.locator(".result-next")).to_contain_text("Good day to spray: today.")
    expect(res).to_contain_text("Live data")
    result_card_ok(page, "#weather-results")
    expect(res.locator(".forecast")).to_be_hidden()  # details only on tap
    open_details(page, "#weather-results")
    expect(res.locator(".forecast")).to_be_visible()
    check_a11y(page, "weather answer")
    # the place is remembered: next time the answer comes first
    page.goto(f"{base}/#/home")
    page.click("#tile-weather")
    expect(res.locator(".result-verdict")).to_contain_text("Heavy rain expected on")
    expect(page.locator("#weather-form")).to_be_hidden()


def test_weather_service_down_message(page, server):
    page.goto(f"{server['base']}/#/weather/place")
    page.fill("#weather-city", "Nashik")
    page.click("#weather-btn")
    expect(page.locator("#weather-results")).to_contain_text("Weather not available")
    expect(page.locator("#weather-results")).to_contain_text("try again later")


# ------------------------------------------------------------------ 4. What to grow

def test_what_to_grow_asks_only_unknowns_and_shows_three(page, server):
    base = server["base"]
    page.goto(f"{base}/#/home")
    page.click("#tile-grow")
    expect(page.locator("#grow-step-hint")).to_have_text("Step 1 of 2")
    check_a11y(page, "grow water question")
    page.click("[data-water=rainfed]")
    expect(page.locator("#grow-step-hint")).to_have_text("Step 2 of 2")
    page.click("[data-soil=black]")
    verdict = page.locator("#season-results .result-verdict")
    expect(verdict).to_contain_text("Good crops for")
    crops = verdict.inner_text().split(":", 1)[1].strip(" .").split(",")
    assert 1 <= len(crops) <= 3, crops
    result_card_ok(page, "#season-results")
    check_a11y(page, "grow result")
    # answers are remembered: no questions next time
    page.goto(f"{base}/#/home")
    page.click("#tile-grow")
    expect(page.locator("#season-results .result-verdict")).to_contain_text("Good crops for")
    expect(page.locator("#grow-step-water")).to_be_hidden()
    # the soil-number model is under "More ways to choose" and also shows at most three
    page.locator("#grow-more > summary").click()
    for sel, v in {"#nitrogen": "90", "#phosphorus": "42", "#potassium": "43", "#temperature": "21", "#humidity": "82", "#ph": "6.5", "#rainfall": "203"}.items():
        page.fill(sel, v)
    page.click("#crop-btn")
    model = page.locator("#crop-results .result-verdict")
    expect(model).to_contain_text("Best matches for your soil numbers")
    assert len(model.inner_text().split(":", 1)[1].strip(" .").split(",")) <= 3
    expect(page.locator("#crop-results")).to_contain_text("Computer guess")


def test_what_to_grow_uses_saved_land_without_questions(page, server):
    base = server["base"]
    register(page, base)
    add_land(page, base, name="Dry field", soil="black", irrigation="rainfed")
    page.goto(f"{base}/#/crops")
    expect(page.locator("#season-results .result-verdict")).to_contain_text("Good crops for")
    expect(page.locator("#grow-step-water")).to_be_hidden()
    expect(page.locator("#grow-step-soil")).to_be_hidden()


# ------------------------------------------------------------------ 5. Market prices

def test_market_answer_first_and_honest_label(page, server):
    base = server["base"]
    page.goto(f"{base}/#/home")
    page.click("#tile-market")
    expect(page.locator("#market-form")).to_be_visible()  # first time: one question
    check_a11y(page, "market question")
    page.select_option("#market-commodity", "wheat")
    page.click("#market-btn")
    res = page.locator("#market-results")
    expect(res.locator(".result-verdict")).to_contain_text("not today's mandi price")  # honesty stays in the verdict
    expect(res).to_contain_text("Reference data")
    result_card_ok(page, "#market-results")
    check_a11y(page, "market answer")
    page.goto(f"{base}/#/home")
    page.click("#tile-market")
    expect(res.locator(".result-verdict")).to_contain_text("Wheat")
    expect(page.locator("#market-form")).to_be_hidden()
    page.click("#market-change")
    expect(page.locator("#market-form")).to_be_visible()
    page.select_option("#market-commodity", "rice")
    page.click("#market-btn")
    expect(res.locator(".result-verdict")).to_contain_text("Rice")


# ------------------------------------------------------------------ navigation, help, guide, language, read aloud

def test_home_has_five_tiles_and_bottom_bar(page, server):
    page.goto(f"{server['base']}/#/home")
    tiles = page.locator(".tile")
    expect(tiles).to_have_count(5)
    for i, label in enumerate(["Check my plant", "Soil and fertilizer", "Weather", "What to grow", "Market prices"]):
        expect(tiles.nth(i)).to_have_text(label)
        expect(tiles.nth(i).locator("svg")).to_have_count(1)
    expect(page.locator(".bottom-nav > *")).to_have_count(3)
    expect(page.locator(".bottom-nav")).to_contain_text("Home")
    expect(page.locator(".bottom-nav")).to_contain_text("Help")
    expect(page.locator(".bottom-nav")).to_contain_text("More")
    expect(page.locator("#back-btn")).to_be_hidden()
    check_a11y(page, "home")
    page.click("#more-btn")
    expect(page.locator("#sheet-nav")).to_contain_text("Yield and profit")
    check_a11y(page, "more sheet")
    # the bottom bar is on every screen, also on a wide screen
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(f"{server['base']}/#/soil")
    expect(page.locator(".bottom-nav")).to_be_visible()
    expect(page.locator("#back-btn")).to_be_visible()


def test_help_has_tip_and_example_per_screen(page, server):
    base = server["base"]
    for route, words in (("home", "big button"), ("soil", "Soil Health Card"), ("crops/water", "three crops"), ("market/ask", "quintal")):
        page.goto(f"{base}/#/{route}")
        page.click("#help-btn")
        expect(page.locator("#help-dialog")).to_be_visible()
        expect(page.locator("#help-dialog")).to_contain_text(words)
        expect(page.locator("#help-example")).not_to_be_empty()
        check_a11y(page, f"help {route}")
        page.keyboard.press("Escape")


def test_first_time_guide_is_skippable_and_shown_once(fresh_page, server):
    page = fresh_page
    page.goto(f"{server['base']}/")
    page.click("#entry-guest")
    expect(page.locator("#guide-dialog")).to_be_visible()
    expect(page.locator("#guide-step")).to_have_text("Step 1 of 3")
    page.click("#guide-next")
    expect(page.locator("#guide-step")).to_have_text("Step 2 of 3")
    page.click("#guide-next")
    expect(page.locator("#guide-next")).to_have_text("Start")
    page.click("#guide-next")
    expect(page.locator("#guide-dialog")).to_be_hidden()
    page.reload()
    expect(page.locator("#page-home")).to_be_visible()
    expect(page.locator("#guide-dialog")).to_be_hidden()
    # it can be opened again from More, and skipped
    page.click("#more-btn")
    page.click("#more-guide")
    expect(page.locator("#guide-dialog")).to_be_visible()
    page.click("#guide-skip")
    expect(page.locator("#guide-dialog")).to_be_hidden()
    assert page.js_errors == [], page.js_errors


def test_language_switch_translates_new_screens(page, server):
    base = server["base"]
    page.goto(f"{base}/#/home")
    page.select_option("#app-language", "hi")
    expect(page.locator("#tile-plant")).to_have_text("मेरा पौधा जाँचें")
    expect(page.locator(".bottom-nav")).to_contain_text("मदद")
    page.click("#tile-soil")
    expect(page.locator("#soil-upload-label")).to_contain_text("मिट्टी रिपोर्ट अपलोड करें")
    page.select_option("#app-language", "ta")
    expect(page.locator("#soil-upload-label")).to_contain_text("மண் அறிக்கையைப் பதிவேற்று")
    page.select_option("#app-language", "en")
    expect(page.locator("#soil-upload-label")).to_contain_text("Upload soil report")


def test_read_aloud_only_when_a_voice_exists_for_the_language(page, server):
    base = server["base"]
    langs = page.evaluate("""() => new Promise((res) => {
      const done = () => res(speechSynthesis.getVoices().map((v) => v.lang.toLowerCase()));
      if (speechSynthesis.getVoices().length) return done();
      speechSynthesis.onvoiceschanged = done; setTimeout(done, 3000);
    })""")
    page.goto(f"{base}/#/market/ask")
    page.select_option("#market-commodity", "wheat")
    page.click("#market-btn")
    button = page.locator("#market-results [data-read-aloud]")
    expect(button).to_be_visible() if any(l.startswith("en") for l in langs) else expect(button).to_be_hidden()
    page.select_option("#app-language", "hi")
    button = page.locator("#market-results [data-read-aloud]")
    expect(page.locator("#market-results .result-verdict")).to_contain_text("क्विंटल")
    expect(button).to_be_visible() if any(l.startswith("hi") for l in langs) else expect(button).to_be_hidden()
