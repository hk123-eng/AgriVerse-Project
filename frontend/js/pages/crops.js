// What to grow: ask only what is not known yet (water, soil), then show at most three crops for this season.
// The soil-number model and the rotation helper are under "More ways to choose".
import { api } from '../api.js';
import { session, on, rememberGuestResult, answers } from '../state.js';
import { $, $$, esc, icon, render, notice, busy, levelBadge, meter, cap, basis, readForm, showFormError, options, resultCard, stepHint, friendlyErrorBox } from '../ui.js';
import { t } from '../i18n.js';
import { ref, go } from '../app.js';

const WATER_NAMES = { rainfed: ['water_rainfed', 'Only rain'], limited: ['water_limited', 'A little irrigation'],
  moderate: ['water_moderate', 'Regular irrigation'], assured: ['water_assured', 'Water whenever needed'] };
const SOIL_TYPES = ['black', 'red', 'alluvial', 'sandy', 'loamy', 'clay'];
let lastRecommendation = null; // latest model result, re-rendered when the page is shown again

export function init() {
  $$('[data-water]').forEach((b) => b.addEventListener('click', () => {
    answers.set('growWater', b.dataset.water);
    const { needSoil } = known();
    go(needSoil ? 'crops/soil' : 'crops/result');
  }));
  $$('[data-soil]').forEach((b) => b.addEventListener('click', () => {
    answers.set('growSoil', b.dataset.soil || 'unknown');
    go('crops/result');
  }));
  $('#grow-change').addEventListener('click', () => { answers.set('growWater', null); answers.set('growSoil', null); });
  $('#season-select').addEventListener('change', loadSeason);
  $('#crop-form').addEventListener('submit', recommend);
  $('#rotation-form').addEventListener('submit', rotation);
  on('ref:loaded', fillCrops);
}

// What the app already knows from the active land or from earlier answers on this device.
function known() {
  const land = session.activeLand;
  const landWater = land?.irrigation_type === 'rainfed' ? 'rainfed' : null; // other irrigation types do not say how much water
  const landSoil = SOIL_TYPES.includes(land?.soil_type) ? land.soil_type : null;
  const water = answers.get('growWater') || landWater;
  const soil = answers.get('growSoil') || landSoil;
  return { water, soil, needWater: !landWater, needSoil: !landSoil, fromLand: Boolean(landWater || landSoil) };
}

function showStep(name) {
  $$('#page-crops [data-step]').forEach((el) => el.classList.toggle('hidden', el.dataset.step !== name));
  const k = known();
  const total = Number(k.needWater) + Number(k.needSoil);
  const n = name === 'water' ? 1 : name === 'soil' ? Number(k.needWater) + 1 : 0;
  $('#grow-step-hint').textContent = n && total ? stepHint(n, total) : '';
}

export function show(step) {
  fillCrops();
  const k = known();
  if (step === 'water') return showStep('water');
  if (step === 'soil') return showStep('soil');
  if (!k.water) return go('crops/water', { replace: true });
  if (!k.soil) return go('crops/soil', { replace: true });
  if (step !== 'result') return go('crops/result', { replace: true });
  showStep('result');
  loadSeason();
  prefillNumbers();
  if (lastRecommendation) renderRecommendation(lastRecommendation); // re-render in the current language
}

function fillCrops() {
  const sel = $('#rot-prev');
  if (sel.dataset.filled || !ref.crops.length) return;
  sel.innerHTML = options(ref.crops, { empty: t('selectCrop', 'Choose a crop') });
  sel.dataset.filled = '1';
}

function top3(list) {
  const good = list.filter((c) => c.water_fit !== false);
  return (good.length ? good : list).slice(0, 3);
}

async function loadSeason() {
  const k = known();
  const soil = k.soil === 'unknown' ? '' : k.soil;
  render('#season-results', `<p class="muted">${esc(t('loading', 'Loading...'))}</p>`);
  try {
    const r = await api.get('/crop/season-plan', { season: $('#season-select').value, water_availability: k.water, soil_type: soil });
    const best = top3(r.crops);
    const names = best.map((c) => cap(c.crop)).join(', ');
    const [wk, wl] = WATER_NAMES[k.water] || ['', k.water];
    render('#season-results', resultCard({
      tone: 'ok',
      verdict: t('vGrow', 'Good crops for {season}: {crops}.', { season: r.season_label, crops: names }),
      next: [t('nextGrow', 'Sow during {window}. Check seed and prices before you decide.', { window: r.sowing_window })],
      badges: ['reference'],
      details: `<p class="small-print">${esc(t('basedOn', 'Based on'))}: ${esc(t(wk, wl))}${soil ? `, ${esc(cap(soil))}` : ''}${k.fromLand ? ` (${esc(t('fromYourLand', 'from your saved land'))})` : ''}.</p>
        <dl class="kv"><dt>Sowing</dt><dd>${esc(r.sowing_window)}</dd><dt>Harvest</dt><dd>${esc(r.harvest_window)}</dd></dl>
        <h3>All crops for this season</h3><div class="table-wrap"><table><thead><tr><th>Crop</th><th>Family</th><th>Water need</th><th class="num">Duration</th><th>Fits your water</th></tr></thead><tbody>
        ${r.crops.map((c) => `<tr><td><strong>${esc(cap(c.crop))}</strong></td><td>${esc(c.family)}</td><td>${esc(cap(c.water_requirement))} (${c.water_mm[0]}-${c.water_mm[1]} mm)</td>
          <td class="num">${c.duration_days ? `${c.duration_days} days` : '-'}</td><td>${c.water_fit === null ? '-' : c.water_fit ? levelBadge('ok', 'Yes') : levelBadge('danger', 'No')}</td></tr>`).join('')}
        </tbody></table></div>
        <h3>Season checklist</h3><ul>${r.tasks.map((x) => `<li><strong>${esc(x.when)}:</strong> ${esc(x.task)}</li>`).join('')}</ul>
        ${basis(r.basis)}`,
    }));
    rememberGuestResult('What to grow', names, r.season_label);
  } catch (err) {
    render('#season-results', friendlyErrorBox(err));
  }
}

// The soil-number model: fill in what is already known (saved soil test, earlier answers); never guess the rest.
async function prefillNumbers() {
  const set = (id, v) => { if (v != null && v !== '' && !$(id).value) $(id).value = v; };
  const prev = answers.get('growNumbers') || {};
  for (const k of ['temperature', 'humidity', 'rainfall']) set(`#${k}`, prev[k]);
  let soil = null;
  if (session.loggedIn && session.activeLandId) {
    try { soil = (await api.get(`/farm-context/${encodeURIComponent(session.activeLandId)}`)).soil.values; } catch { /* optional */ }
  }
  soil = soil || Object.fromEntries(['ph', 'nitrogen', 'phosphorus', 'potassium'].map((k) => [k, $(`#soil-${k}`)?.value || null]));
  for (const k of ['nitrogen', 'phosphorus', 'potassium', 'ph']) set(`#${k}`, soil?.[k] ?? prev[k]);
}

function fit(v, okText, badText) {
  if (v === null || v === undefined) return '';
  return v ? levelBadge('ok', okText) : levelBadge('danger', badText);
}

async function recommend(e) {
  e.preventDefault();
  showFormError('#crop-error', null);
  try {
    const d = readForm(e.currentTarget, { numbers: ['nitrogen', 'phosphorus', 'potassium', 'temperature', 'humidity', 'ph', 'rainfall'] });
    answers.set('growNumbers', { temperature: d.temperature, humidity: d.humidity, rainfall: d.rainfall });
    const k = known();
    const body = { ...d, season: $('#season-select').value || null, water_availability: k.water || null };
    const r = await busy($('#crop-btn'), () => api.post('/crop/recommend', body), t('checking', 'Checking...'));
    lastRecommendation = r;
    const best = r.recommendations.slice(0, 3);
    rememberGuestResult('What to grow', `Best match: ${best[0]?.crop_name || '-'}`, best.map((c) => `${c.crop_name} ${c.suitability}%`).join(', '));
    renderRecommendation(r);
  } catch (err) {
    if (err.name === 'FormError') showFormError('#crop-error', err);
    else render('#crop-results', friendlyErrorBox(err));
  }
}

function renderRecommendation(r) {
  const m = r.method;
  const best = r.recommendations.slice(0, 3);
  render('#crop-results', resultCard({
    tone: m.warning || best[0]?.water_fit === false ? 'warn' : 'ok',
    verdict: t('vModelGrow', 'Best matches for your soil numbers: {crops}.', { crops: best.map((c) => c.crop_name).join(', ') }),
    next: [m.warning || (best[0]?.water_fit === false
      ? t('nextNeedsWater', '{crop} needs more water than you have. Plan irrigation, or choose from the season list above.', { crop: best[0].crop_name })
      : t('nextModelGrow', 'Compare with the season list above before you decide.'))],
    badges: ['model'],
    details: `${best.map((c) => `<div class="card"><h4>${icon('sprout')} ${esc(c.crop_name)}</h4><p>Suitability ${c.suitability}%</p>${meter(c.suitability)}
        <p>${fit(c.season_fit, 'Fits season', 'Wrong season')} ${fit(c.water_fit, 'Water OK', 'Needs more water')}</p>
        ${c.notes.length ? `<p class="small-print">${c.notes.map(esc).join('; ')}</p>` : ''}</div>`).join('')}
      <h3>About this recommendation</h3>
      <p><strong>Method:</strong> ${esc(cap(m.type))}${m.model ? ` - ${esc(m.model)}` : ''}</p>
      ${m.test_accuracy != null ? `<p>Held-out test accuracy on its dataset: ${(m.test_accuracy * 100).toFixed(1)}% (${(m.test_accuracy_with_measurement_noise * 100).toFixed(1)}% with simulated measurement noise). Covers ${m.crops_covered} crops.</p>` : ''}
      ${m.limitations?.length ? `<p class="notice-label">Limitations</p><ul>${m.limitations.map((l) => `<li>${esc(l)}</li>`).join('')}</ul>` : ''}
      ${basis(r.basis)}`,
  }));
}

async function rotation(e) {
  e.preventDefault();
  const prev = $('#rot-prev').value;
  if (!prev) return render('#rotation-results', notice('error', t('selectCrop', 'Choose a crop'), ''));
  try {
    const r = await busy($('#rotation-btn'), () => api.post('/crop/rotation', {
      previous_crop: prev, next_season: $('#rot-season').value || null, water_availability: known().water || null,
    }), t('checking', 'Checking...'));
    const best = r.recommended.slice(0, 3);
    const item = (o) => `<li><strong>${esc(cap(o.crop))}</strong> (${esc(o.family)}): ${o.reasons.map(esc).join('; ') || 'No specific rule applies.'}</li>`;
    render('#rotation-results', resultCard({
      tone: best.length ? 'ok' : 'warn',
      verdict: best.length ? t('vRotation', 'After {crop}, good next crops: {crops}.', { crop: cap(r.previous_crop), crops: best.map((o) => cap(o.crop)).join(', ') })
        : t('vRotationNone', 'No crop scored well after {crop} for this season.', { crop: cap(r.previous_crop) }),
      next: [r.avoid.length ? t('nextRotationAvoid', 'Avoid: {crops}.', { crops: r.avoid.slice(0, 3).map((o) => cap(o.crop)).join(', ') }) : ''],
      badges: ['rule'],
      details: `<h3>Good choices</h3><ul>${best.map(item).join('') || '<li>-</li>'}</ul>
        ${r.avoid.length ? `<h3>Avoid</h3><ul>${r.avoid.map(item).join('')}</ul>` : ''}
        <h3>Rules used</h3><pre class="read-text">${esc(r.rules)}</pre>${basis(r.basis)}`,
    }));
  } catch (err) {
    render('#rotation-results', friendlyErrorBox(err));
  }
}
