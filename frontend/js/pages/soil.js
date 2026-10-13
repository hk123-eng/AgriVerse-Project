// Soil and fertilizer: upload a report (or type values) -> check the values -> soil result, then a fertilizer
// plan for one crop on the same screen.
import { api } from '../api.js';
import { session, on, rememberGuestResult, answers } from '../state.js';
import { $, $$, esc, render, notice, busy, levelBadge, cap, basis, showFormError, options, resultCard, stepHint, friendlyError, friendlyErrorBox } from '../ui.js';
import { t } from '../i18n.js';
import { ref, go } from '../app.js';

export const PARAMS = [
  ['ph', 'Soil pH', '', '0.1'], ['ec', 'EC', 'dS/m', '0.01'], ['organic_carbon', 'Organic carbon', '%', '0.01'],
  ['nitrogen', 'Available N', 'kg/ha', '1'], ['phosphorus', 'Available P', 'kg/ha', '0.1'], ['potassium', 'Available K', 'kg/ha', '1'],
  ['sulphur', 'Sulphur (S)', 'mg/kg', '0.1'], ['zinc', 'Zinc (Zn)', 'mg/kg', '0.01'], ['iron', 'Iron (Fe)', 'mg/kg', '0.1'],
  ['copper', 'Copper (Cu)', 'mg/kg', '0.01'], ['manganese', 'Manganese (Mn)', 'mg/kg', '0.1'], ['boron', 'Boron (B)', 'mg/kg', '0.01'],
];
const MAIN = ['ph', 'nitrogen', 'phosphorus', 'potassium']; // shown first; the rest are under "More values"

let source = 'manual';
let filePath = null;
let lastAnalysis = null;
let lastSaved = false;
let lastPlan = null;

function field([k, label, unit, step]) {
  return `<div class="field"><label for="soil-${k}">${esc(label)}${unit ? ` (${esc(unit)})` : ''}</label>
    <input id="soil-${k}" name="${k}" type="number" inputmode="decimal" step="${step}" min="0">
    <span class="hint" id="soil-${k}-src"></span></div>`;
}

export function init() {
  render('#soil-fields', PARAMS.filter(([k]) => MAIN.includes(k)).map(field).join(''));
  render('#soil-fields-more', PARAMS.filter(([k]) => !MAIN.includes(k)).map(field).join(''));
  $('#soil-file').addEventListener('change', extract);
  $('#soil-manual-link').addEventListener('click', () => {
    source = 'manual';
    filePath = null;
    render('#soil-extract-note', '');
  });
  $('#soil-values-form').addEventListener('submit', (e) => { e.preventDefault(); analyze(); });
  $('#fertilizer-form').addEventListener('submit', plan);
  on('ref:loaded', fillCrops);
}

function showStep(name) {
  $$('#page-soil [data-step]').forEach((el) => el.classList.toggle('hidden', el.dataset.step !== name));
  $('#soil-step-hint').textContent = stepHint({ start: 1, values: 2, result: 3 }[name], 3);
}

export function show(step) {
  fillCrops();
  if (step === 'values') {
    showStep('values');
    if (session.activeLandId && !$('#soil-land').value) $('#soil-land').value = session.activeLandId;
    return;
  }
  if (step === 'result') {
    if (!lastAnalysis) return go('soil', { replace: true });
    // rebuilt on every visit so a language change re-renders the result in the new language
    renderAnalysis(lastAnalysis, lastSaved);
    if (lastPlan) renderPlan(lastPlan, { scroll: false });
    showStep('result');
    return;
  }
  showStep('start');
}

function fillCrops() {
  const sel = $('#fert-crop');
  if (!ref.fertCrops.length) return;
  const keep = sel.value || answers.get('fertCrop') || '';
  sel.innerHTML = options(ref.fertCrops, { empty: t('selectCrop', 'Choose a crop'), selected: keep });
}

function values() {
  const v = {};
  for (const [k] of PARAMS) {
    const raw = $(`#soil-${k}`).value.trim();
    if (raw !== '') v[k] = Number(raw);
  }
  return v;
}

async function extract() {
  const file = $('#soil-file').files[0];
  if (!file) return;
  const form = new FormData();
  form.append('file', file);
  render('#soil-extract-result', `<p class="muted">${esc(t('soilReading', 'Reading your report...'))}</p>`);
  try {
    const r = await api.upload('/soil/extract', form);
    source = r.method;
    filePath = r.file_path;
    for (const [k] of PARAMS) {
      const found = r.values[k];
      $(`#soil-${k}`).value = found ? found.value : '';
      $(`#soil-${k}-src`).textContent = found ? `Read as "${found.source_text}"${found.confidence !== 'high' ? ` - ${found.confidence} confidence` : ''}` : '';
    }
    const n = Object.keys(r.values).length;
    render('#soil-extract-result', '');
    render('#soil-extract-note', notice(r.uncertain || n === 0 ? 'info' : 'success',
      t('soilFound', '{n} values found in your report', { n }),
      `${n === 0 ? `<p>${esc(t('soilNothingRead', 'Nothing could be read. Please type the values from your report.'))}</p>` : ''}
       <p class="small-print">${esc(r.message)}</p>
       ${r.storage_note ? `<p class="small-print">${esc(r.storage_note)}</p>` : ''}
       <details><summary>${esc(t('showReadText', 'Show the text that was read'))}</summary><pre class="read-text">${esc(r.raw_text_preview)}</pre></details>`));
    go('soil/values');
  } catch (err) {
    render('#soil-extract-result', friendlyErrorBox(err, t('errReport', 'Could not read the report')) +
      `<p><a href="#/soil/values" class="small-link">${esc(t('soilManualLink', 'Enter values yourself'))}</a></p>`);
  } finally {
    $('#soil-file').value = '';
  }
}

async function analyze() {
  showFormError('#soil-values-error', null);
  const v = values();
  if (!Object.keys(v).length) return showFormError('#soil-values-error', t('errSoilEmpty', 'Enter at least one soil value, or upload your report.'));
  const save = session.loggedIn && $('#soil-save').checked;
  try {
    let a;
    let saved = false;
    if (save) {
      const r = await busy($('#soil-analyze-btn'), () => api.post('/soil/reports', {
        land_id: $('#soil-land').value || null, source, file_path: filePath, values: v,
      }), t('checking', 'Checking...'));
      a = r.analysis;
      saved = true;
    } else {
      a = await busy($('#soil-analyze-btn'), () => api.post('/soil/analyze', { values: v }), t('checking', 'Checking...'));
    }
    lastAnalysis = a;
    lastSaved = saved;
    lastPlan = null;
    renderAnalysis(a, saved);
    rememberGuestResult('Soil check', a.soil_score != null ? `Soil score ${a.soil_score}/100` : 'Soil values checked',
      a.deficiencies.length ? `Low: ${a.deficiencies.map(cap).join(', ')}` : 'No shortages in the values entered');
    render('#fertilizer-results', '');
    go('soil/result');
  } catch (err) {
    showFormError('#soil-values-error', friendlyError(err));
  }
}

function renderAnalysis(a, saved) {
  const rows = a.findings.map((f) => `<tr><td>${esc(f.label)}</td><td class="num">${esc(f.value)} ${esc(f.unit)}</td>
    <td>${levelBadge(f.status === 'deficient' ? 'deficient' : f.status === 'attention' ? 'attention' : 'ok', cap(f.rating))}</td><td>${esc(f.note)}</td></tr>`).join('');
  const low = a.deficiencies.map(cap).join(', ');
  render('#soil-analysis', resultCard({
    tone: a.deficiencies.length ? 'warn' : 'ok',
    verdict: a.deficiencies.length ? t('vSoilLow', 'Your soil is low in: {list}.', { list: low }) : t('vSoilOk', 'No shortages found in the values you entered.'),
    next: [t('nextSoil', 'Choose your crop below to get a fertilizer plan.')],
    badges: ['rule'],
    details: `${a.soil_score != null ? `<p><strong>${esc(t('soilScore', 'Soil score'))}: ${a.soil_score}/100</strong> - share of tested values in the good range.</p>` : ''}
      ${a.problems.length ? notice('error', 'Some values were ignored', `<ul>${a.problems.map((p) => `<li>${esc(p)}</li>`).join('')}</ul>`) : ''}
      <div class="table-wrap"><table><thead><tr><th>Value</th><th class="num">Your result</th><th>Rating</th><th>Meaning</th></tr></thead><tbody>${rows}</tbody></table></div>
      ${a.missing.length ? `<p class="small-print">Not tested: ${a.missing.map((m) => esc(cap(m))).join(', ')}.</p>` : ''}
      ${basis(a.basis)}`,
  }) + (saved ? `<p class="small-print">${esc(t('soilSaved', 'Saved to your records.'))}</p>` : ''));
}

async function plan(e) {
  e.preventDefault();
  const crop = $('#fert-crop').value;
  if (!crop) return render('#fertilizer-results', notice('error', t('selectCrop', 'Choose a crop'), ''));
  answers.set('fertCrop', crop);
  const v = values();
  try {
    const p = await busy($('#fert-btn'), () => api.post('/fertilizer/plan', {
      crop, growth_stage: $('#fert-stage').value || null,
      values: Object.keys(v).length ? v : null, land_id: session.loggedIn ? ($('#soil-land').value || null) : null,
    }), t('checking', 'Checking...'));
    lastPlan = p;
    renderPlan(p);
  } catch (err) {
    render('#fertilizer-results', friendlyErrorBox(err, t('errPlan', 'Could not make a fertilizer plan')));
  }
}

function renderPlan(p, { scroll = true } = {}) {
  const needs = p.nutrient_needs.map((n) => `<tr><td><strong>${esc(n.nutrient)}</strong></td><td>${esc(cap(n.soil_rating))}</td>
    <td class="num">${n.range_kg_per_ha[0]}-${n.range_kg_per_ha[1]}</td><td class="num">${n.range_kg_per_acre[0]}-${n.range_kg_per_acre[1]}</td>
    <td>${esc(n.category)}</td><td>${esc(n.adjustment)}</td></tr>`).join('');
  const schedule = p.schedule.map((s) => `<tr${s.current ? ' aria-current="step"' : ''}><td>${s.current ? levelBadge('ok', 'Now') : ''} ${esc(s.timing)}</td><td>${esc(s.apply)}</td></tr>`).join('');
  const now = p.schedule.find((s) => s.current) || p.schedule[0];
  render('#fertilizer-results', resultCard({
    tone: 'neutral',
    verdict: t('vFert', 'Fertilizer plan for {crop}.', { crop: cap(p.crop) }),
    next: [p.stage_note || (now ? `${now.timing}: ${now.apply}` : '')],
    badges: ['rule', 'estimate'],
    safety: 'fertilizer',
    details: `${p.values_source === 'none' ? notice('info', 'No soil values', '<p>General ranges are shown. A soil test gives a much better plan.</p>') : `<p class="small-print">Soil values: ${esc(p.values_source)}.</p>`}
      <h3>Nutrients for the season</h3>
      <div class="table-wrap"><table><thead><tr><th>Nutrient</th><th>Soil test</th><th class="num">kg/ha</th><th class="num">kg/acre</th><th>Fertilizer type</th><th>Adjustment</th></tr></thead><tbody>${needs}</tbody></table></div>
      <p class="small-print">These are kilograms of the nutrient (N, P2O5, K2O), not of the fertilizer product. Product amounts depend on the bag's nutrient content - check the label.</p>
      <h3>When to apply</h3>
      <div class="table-wrap"><table><thead><tr><th>When</th><th>Apply</th></tr></thead><tbody>${schedule}</tbody></table></div>
      ${p.micronutrients.length ? `<h3>Micronutrients</h3><ul>${p.micronutrients.map((m) => `<li><strong>${esc(m.nutrient)}:</strong> ${esc(m.category)}. ${esc(m.note)}</li>`).join('')}</ul>` : ''}
      ${p.amendments.length ? `<h3>Soil improvement</h3><ul>${p.amendments.map((a) => `<li>${esc(a)}</li>`).join('')}</ul>` : ''}
      <p>${esc(p.safety)}</p>
      ${basis(p.basis)}`,
  }));
  if (scroll) $('#fertilizer-results').scrollIntoView({ behavior: 'smooth', block: 'start' });
}
