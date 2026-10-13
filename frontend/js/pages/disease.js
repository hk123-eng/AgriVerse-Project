// Check my plant: photo -> plant (optional, "Not sure" by default) -> result. History lives at #/disease/history.
import { api } from '../api.js';
import { session, on, rememberGuestResult } from '../state.js';
import { $, $$, esc, icon, render, notice, busy, levelBadge, meter, cap, fmtDate, basis, toast, resultCard, stepHint, friendlyError, friendlyErrorBox } from '../ui.js';
import { t } from '../i18n.js';
import { ref, go } from '../app.js';

let selectedFile = null;
let previewUrl = null;
let last = null; // { result, photoUrl } of the latest check, shown on the result step
let prefilledFor = null;
const thumbUrls = [];

export function init() {
  const input = $('#file-input');
  const zone = $('#upload-area');
  input.addEventListener('change', () => selectFile(input.files[0]));
  zone.addEventListener('dragover', (e) => { e.preventDefault(); zone.classList.add('dragover'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('dragover'));
  zone.addEventListener('drop', (e) => {
    e.preventDefault();
    zone.classList.remove('dragover');
    if (e.dataTransfer.files.length) selectFile(e.dataTransfer.files[0]);
  });
  $('#disease-form').addEventListener('submit', analyze);
  $('#history-land').addEventListener('change', loadHistory);
  $('#history-list').addEventListener('click', (e) => {
    const b = e.target.closest('[data-scan]');
    if (b) showScan(b.dataset.scan, b);
  });
  on('ref:loaded', fillCrops);
  on('auth:changed', applyAudience);
}

function applyAudience() {
  $('#disease-home-note').classList.toggle('hidden', !session.isHomeGrower);
}

function showStep(name) {
  $$('#page-disease [data-step]').forEach((el) => el.classList.toggle('hidden', el.dataset.step !== name));
  const n = { photo: 1, crop: 2, result: 3 }[name];
  $('#disease-step-hint').textContent = n ? stepHint(n, 3) : '';
}

export function show(step) {
  applyAudience();
  fillCrops();
  if (step === 'history') {
    if (!session.loggedIn) return go('account', { replace: true });
    showStep('history');
    return loadHistory();
  }
  if (step === 'crop') {
    if (!selectedFile) return go('disease', { replace: true });
    showStep('crop');
    $('#disease-error').textContent = '';
    prefillFromProfile();
    return;
  }
  if (step === 'result') {
    if (!last) return go('disease', { replace: true });
    // rebuilt on every visit so a language change re-renders the result in the new language
    if (last.rejected) renderRejected(last.rejected);
    else renderResult(last.result, last.photoUrl);
    showStep('result');
    return;
  }
  showStep('photo');
}

function fillCrops() {
  const info = ref.diseaseInfo;
  if (!info) return;
  const sel = $('#disease-crop');
  if (sel.dataset.filled) return;
  const supported = info.supported_crops.map((c) => [c.toLowerCase(), c]);
  const others = ref.crops.filter((c) => !supported.some(([v]) => v === c))
    .map((c) => [c, `${cap(c)} (${t('notCovered', 'not covered')})`]);
  sel.innerHTML = `<option value="">${esc(t('notSure', 'Not sure'))}</option>`
    + `<optgroup label="${esc(t('coveredCrops', 'Covered by the check'))}">${supported.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join('')}</optgroup>`
    + (others.length ? `<optgroup label="${esc(t('otherCrops', 'Other crops'))}">${others.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join('')}</optgroup>` : '');
  sel.dataset.filled = '1';
}

// Growth stage and land come from the saved profile when possible (the active land and its crop cycle).
async function prefillFromProfile() {
  if (!session.loggedIn || !session.activeLandId || prefilledFor === selectedFile) return;
  prefilledFor = selectedFile;
  $('#disease-land').value = session.activeLandId;
  try {
    const ctx = await api.get(`/farm-context/${encodeURIComponent(session.activeLandId)}`);
    if (!$('#disease-stage').value && ctx.crop.growthStage) $('#disease-stage').value = ctx.crop.growthStage;
  } catch { /* optional: the check works without it */ }
}

function selectFile(file) {
  if (!file) return;
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
    toast(t('errPhotoType', 'Please choose a JPG, PNG or WEBP photo.'), 'error');
    return;
  }
  if (file.size > 10 * 1024 * 1024) {
    toast(t('errPhotoSize', 'The photo is larger than 10 MB. Please use a smaller photo.'), 'error');
    return;
  }
  selectedFile = file;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = URL.createObjectURL(file);
  $('#preview-small').src = previewUrl;
  $('#file-input').value = '';
  go('disease/crop');
}

async function analyze(e) {
  e.preventDefault();
  if (!selectedFile) return go('disease');
  const form = new FormData();
  form.append('image', selectedFile);
  const crop = $('#disease-crop').value;
  const stage = $('#disease-stage').value;
  const land = session.loggedIn ? $('#disease-land').value : '';
  if (crop) form.append('crop', crop);
  if (stage) form.append('growthStage', stage);
  if (land) form.append('farmId', land);
  $('#disease-error').textContent = '';
  try {
    const result = await busy($('#analyze-btn'), () => api.upload('/disease/detect', form), t('checking', 'Checking...'));
    last = { result, photoUrl: previewUrl };
    renderResult(result, previewUrl);
    rememberGuestResult('Plant check', result.status === 'inconclusive' ? 'Not sure - no diagnosis'
      : `${result.prediction.crop}: ${result.prediction.condition}`, '');
    go('disease/result');
  } catch (err) {
    if (err.status === 422 && err.detail && typeof err.detail === 'object' && err.detail.retake_guidance) {
      last = { rejected: err.detail };
      renderRejected(err.detail);
      go('disease/result');
    } else {
      $('#disease-error').textContent = err.status === 503
        ? t('errModel', 'The plant check is not available right now. Please try again later.')
        : friendlyError(err);
    }
  }
}

// ---------------------------------------------------------------- result

function pct(c) { return c == null ? '-' : `${Math.round(c * 100)}%`; }
function list(items) { return items && items.length ? `<ul>${items.map((i) => `<li>${esc(i)}</li>`).join('')}</ul>` : '<p class="muted">-</p>'; }

function tips(items) {
  return `<ul class="tips">${(items || []).slice(0, 3).map((g) => `<li>${esc(g)}</li>`).join('')}</ul>`;
}

function renderRejected(detail, target = '#disease-results') {
  render(target, resultCard({
    tone: 'unknown', verdict: t('vPhotoRejected', 'This photo could not be checked.'),
    next: [t('nextTryTips', 'Please take a new photo with these tips:')],
    details: `<p>${esc(detail.message)}</p>`,
  }) + tips(detail.retake_guidance));
}

function topPredictions(preds, title) {
  if (!preds || !preds.length) return '';
  return `<h3>${esc(title)}</h3><div class="table-wrap"><table><thead><tr><th>Plant</th><th>Problem</th><th class="num">${esc(t('confidence', 'Computer\'s confidence'))}</th></tr></thead><tbody>
    ${preds.map((p) => `<tr><td>${esc(p.crop)}</td><td>${esc(p.condition)}</td><td class="num">${pct(p.confidence)}</td></tr>`).join('')}</tbody></table></div>`;
}

function about(r) {
  const m = r.modelInfo || {};
  return `<h3>${esc(t('aboutCheck', 'About this check'))}</h3>
    <p><strong>Model:</strong> ${esc(m.modelName)}<br><strong>Trained on:</strong> ${esc(m.trainedOn)}</p>
    <p class="notice-label">Limitations</p>${list(m.limitations)}
    ${r.severity?.formula ? `<p><strong>Severity formula:</strong> ${esc(r.severity.formula)}</p>` : ''}
    ${r.health?.formula ? `<p><strong>Leaf health score formula:</strong> ${esc(r.health.formula)}</p>` : ''}
    ${r.plant_health?.formula ? `<p><strong>Plant Health Score:</strong> ${esc(r.plant_health.formula)}</p>` : ''}`;
}

function plantHealthBlock(ph) {
  if (!ph || ph.score == null) return '';
  const rows = ph.components.map((c) => `<tr><td>${esc(c.label)}</td><td>${c.used ? levelBadge('ok', 'Used') : '<span class="badge badge-neutral">Not available</span>'}</td>
    <td class="num">${c.used ? `${esc(c.value)} (${Math.round(c.effective_weight * 100)}%)` : '-'}</td></tr>
    <tr><td colspan="3" class="muted">${esc(c.detail)}</td></tr>`).join('');
  return `<h3>${icon('heart-pulse')} Plant Health Score: ${esc(ph.score)}/100 ${levelBadge(ph.band === 'good' ? 'good' : ph.band === 'poor' ? 'danger' : 'medium', cap(ph.band))}</h3>
    ${meter(ph.score, 100, ph.band === 'poor' ? 'danger' : ph.band === 'fair' ? 'neutral' : '')}
    <div class="table-wrap" style="margin-top:0.75rem;"><table><thead><tr><th>Part</th><th>Status</th><th class="num">Score (weight)</th></tr></thead><tbody>${rows}</tbody></table></div>
    ${basis(ph.basis)}`;
}

function treatmentBlock(tr) {
  if (!tr) return '';
  const home = session.isHomeGrower;
  if (tr.status === 'healthy') {
    return `<h3>${icon('shield-check')} No pesticide needed</h3><p>${esc(tr.control_type)}</p><h4>Keep the plant healthy</h4>${list([...tr.cultural, ...tr.prevention])}`;
  }
  const chemical = `<div data-treatment="chemical"><h4>${home ? 'Chemical control - only as a last resort' : 'Chemical control (active-ingredient class)'}</h4>${list(tr.active_ingredient_classes)}</div>`;
  const organic = `<div data-treatment="organic"><h4>Organic / biological options</h4>${list(tr.organic)}</div>`;
  const cultural = `<div data-treatment="cultural"><h4>${home ? 'Garden practices now' : 'Field practices now'}</h4>${list(tr.cultural)}</div>`;
  const prevention = `<div data-treatment="prevention"><h4>Prevention next season</h4>${list(tr.prevention)}</div>`;
  // Home growers: organic and cultural options first, chemicals last, with a stronger safety note.
  const order = home ? [organic, cultural, prevention, chemical] : [chemical, organic, cultural, prevention];
  return `<h3>${icon('pill')} Treatment options for ${esc(tr.condition)}</h3>
    <dl class="kv"><dt>Cause</dt><dd>${esc(cap(tr.pathogen_type))} - <em>${esc(tr.pathogen)}</em></dd><dt>Approach</dt><dd>${esc(tr.control_type)}</dd></dl>
    ${tr.note ? notice('info', '', `<p>${esc(tr.note)}</p>`) : ''}
    ${home ? `<div class="notice notice-error" id="home-safety-note" style="margin-top:1rem;">${icon('shield-alert')}<div><p class="notice-label">At home, try the organic and garden options first</p>
      <p>Pesticides used near a house reach children, pets, food and water easily. Remove badly affected leaves first and use the options below. If you still use a chemical product, use only one labelled for home-garden use, follow its label exactly, never spray indoors or near food, keep children and pets away, wear gloves and wash your hands and any produce afterwards. If unsure, ask a local nursery or the Krishi Vigyan Kendra.</p></div></div>` : ''}
    <div class="grid grid-2" style="margin-top:1rem;">
      ${order.join('\n      ')}
    </div>
    <div class="notice notice-error" style="margin-top:1rem;">${icon('triangle-alert')}<div><p class="notice-label">Safety</p>${list(tr.safety)}<p><strong>${esc(tr.confirm)}</strong></p></div></div>
    <p class="small-print">No brand names or doses are given on purpose: the correct dose, interval and pre-harvest period are on the registered product's label.</p>`;
}

function whereBlock(r, photoUrl) {
  return `<h3>${esc(t('whereProblem', 'Where the problem is'))}</h3>
    <div class="img-pair">
      <figure><img src="${esc(photoUrl || '')}" alt="Your leaf photo"><figcaption>${esc(t('yourPhoto', 'Your photo'))}</figcaption></figure>
      ${r.explainability?.visualization
        ? `<figure><img src="data:image/png;base64,${r.explainability.visualization}" alt="${esc(t('whereProblem', 'Where the problem is'))}"><figcaption>${esc(t('whereProblem', 'Where the problem is'))}</figcaption></figure>`
        : `<p class="muted">${esc(t('noHeatmap', 'Not available for this result.'))}</p>`}
    </div>
    <p class="small-print">${esc(t('whereProblemNote', 'Warm colours show the part of the photo the computer looked at most. It does not outline the disease exactly.'))}</p>`;
}

function saveLine(r) {
  if (r.saved) return `<p class="small-print">${icon('circle-check')} ${esc(t('savedHistory', 'Saved to your plant checks.'))}</p>`;
  return r.save_note ? `<p class="small-print">${esc(t('guestPhotoDiscarded', r.save_note))}</p>` : '';
}

export function renderResult(r, photoUrl, target = '#disease-results') {
  let html;
  if (r.status === 'inconclusive') {
    html = resultCard({
      tone: 'unknown', verdict: t('vInconclusive', 'We could not tell from this photo.'),
      next: [t('nextTryTips', 'Please take a new photo with these tips:')], badges: ['model'],
      details: `<p>${esc(r.uncertainty.message)}</p>${topPredictions(r.top_predictions, t('unsureGuesses', 'The computer\'s unsure guesses (not a diagnosis)'))}${about(r)}`,
    }) + tips(r.retake_guidance);
  } else {
    const healthy = r.status === 'healthy';
    const tr = r.treatment || {};
    const firstStep = session.isHomeGrower ? (tr.organic?.[0] || tr.cultural?.[0]) : (tr.cultural?.[0] || tr.organic?.[0]);
    const sev = r.severity?.level;
    html = resultCard({
      tone: healthy ? 'ok' : 'danger',
      verdict: healthy ? t('vHealthy', 'Your {crop} leaf looks healthy.', { crop: r.prediction.crop })
        : t('vDiseased', 'Your {crop} leaf may have {condition}.', { crop: r.prediction.crop, condition: r.prediction.condition }),
      sure: r.uncertainty.level,
      next: healthy ? [t('nextHealthy', 'No spray is needed. Keep checking your plants every week.')]
        : [firstStep, t('nextSeeDetails', 'Tap "See more details" for all treatment options.')],
      badges: healthy ? ['model'] : ['model', 'estimate'],
      safety: healthy ? null : (session.isHomeGrower ? 'home' : 'pesticide'),
      details: `<dl class="kv">
          <dt>${esc(t('confidence', 'Computer\'s confidence'))}</dt><dd>${pct(r.prediction.confidence)}</dd>
          ${sev ? `<dt>${esc(t('severity', 'How bad'))}</dt><dd>${esc(sev)} (${esc(t('estimateWord', 'estimate'))})</dd>` : ''}
          <dt>${esc(t('affectedArea', 'Leaf area affected'))}</dt><dd>${r.severity?.affectedAreaPercent ?? '-'}% (${esc(t('estimateWord', 'estimate'))})</dd>
          <dt>${esc(t('leafScore', 'Leaf health score'))}</dt><dd>${r.health?.score ?? '-'}/100</dd></dl>
        <p class="small-print">${esc(r.uncertainty.message)}</p>
        ${basis(r.severity?.basis, 'Affected area')}
        ${whereBlock(r, photoUrl)}
        ${plantHealthBlock(r.plant_health)}
        ${treatmentBlock(r.treatment)}
        ${topPredictions(r.top_predictions, t('otherPossibilities', 'Other possibilities the computer considered'))}
        ${about(r)}`,
    });
  }
  render(target, html + saveLine(r));
}

// ---------------------------------------------------------------- history (My plant checks)

function trendChart(scans) {
  const pts = scans.filter((s) => s.health_score != null || s.plant_health_score != null).slice().reverse();
  if (pts.length < 2) return `<p class="muted">${esc(t('trendNeedsTwo', 'At least two checks with a score are needed to show a trend.'))}</p>`;
  const W = 600, H = 200, P = 36;
  const xs = (i) => P + (i * (W - 2 * P)) / (pts.length - 1);
  const ys = (v) => H - P - (v / 100) * (H - 2 * P);
  const val = (s) => s.plant_health_score ?? s.health_score;
  const path = pts.map((s, i) => `${i ? 'L' : 'M'}${xs(i).toFixed(1)},${ys(val(s)).toFixed(1)}`).join(' ');
  const desc = pts.map((s) => `${fmtDate(s.timestamp)}: ${val(s)}`).join('; ');
  return `<div class="trend"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Health score trend: ${esc(desc)}">
    <line class="axis" x1="${P}" y1="${ys(0)}" x2="${W - P}" y2="${ys(0)}"/><line class="axis" x1="${P}" y1="${ys(50)}" x2="${W - P}" y2="${ys(50)}" stroke-dasharray="4 4"/>
    <line class="axis" x1="${P}" y1="${ys(100)}" x2="${W - P}" y2="${ys(100)}"/>
    <text x="0" y="${ys(100) + 5}">100</text><text x="8" y="${ys(50) + 5}">50</text><text x="16" y="${ys(0) + 5}">0</text>
    <path class="line" d="${path}"/>${pts.map((s, i) => `<circle class="dot" cx="${xs(i)}" cy="${ys(val(s))}" r="4"/>`).join('')}
  </svg></div>`;
}

async function loadHistory() {
  if (!session.loggedIn) return;
  thumbUrls.splice(0).forEach((u) => URL.revokeObjectURL(u));
  render('#history-detail', '');
  render('#history-list', `<p class="muted">${esc(t('loading', 'Loading...'))}</p>`);
  try {
    const { scans, total } = await api.get('/disease/scans', { farm_id: $('#history-land').value, limit: 50 });
    $('#history-trend-box').classList.toggle('hidden', !scans.length);
    if (!scans.length) {
      render('#history-list', `<div class="card empty">${icon('images')}<p>${esc(t('noChecksYet', 'No saved plant checks yet.'))}</p></div>`);
      return;
    }
    render('#history-trend', trendChart(scans));
    render('#history-list', `<p>${total}</p><div class="thumbs">${scans.map((s) => `
      <button type="button" class="thumb" data-scan="${esc(s.scan_id)}" aria-pressed="false">
        <span class="ph" data-thumb="${esc(s.scan_id)}" role="img" aria-label="Leaf photo"></span>
        <span class="meta"><strong>${esc(s.condition)}</strong>${levelBadge(s.status)}<br>${esc(fmtDate(s.timestamp))}</span>
      </button>`).join('')}</div>`);
    for (const s of scans.filter((x) => x.has_image)) {
      api.imageUrl(`/disease/scans/${encodeURIComponent(s.scan_id)}/image`, { kind: 'thumb' }).then((url) => {
        thumbUrls.push(url);
        const ph = document.querySelector(`[data-thumb="${CSS.escape(s.scan_id)}"]`);
        if (ph) ph.outerHTML = `<img src="${url}" alt="Leaf photo from ${esc(fmtDate(s.timestamp))}">`;
      }).catch(() => {});
    }
  } catch (err) {
    render('#history-list', friendlyErrorBox(err));
  }
}

async function showScan(id, button) {
  $$('#history-list [data-scan]').forEach((b) => b.setAttribute('aria-pressed', String(b === button)));
  render('#history-detail', `<p class="muted">${esc(t('loading', 'Loading...'))}</p>`);
  try {
    const s = await api.get(`/disease/scans/${encodeURIComponent(id)}`);
    const photo = s.has_image ? await api.imageUrl(`/disease/scans/${encodeURIComponent(id)}/image`) : null;
    const cam = s.has_gradcam ? await api.imageUrl(`/disease/scans/${encodeURIComponent(id)}/image`, { kind: 'gradcam' }) : null;
    if (photo) thumbUrls.push(photo);
    if (cam) thumbUrls.push(cam);
    const healthy = s.status === 'healthy';
    const verdict = s.status === 'inconclusive' ? t('vInconclusive', 'We could not tell from this photo.')
      : healthy ? t('vHealthy', 'Your {crop} leaf looks healthy.', { crop: cap(s.crop) || '' })
        : t('vDiseased', 'Your {crop} leaf may have {condition}.', { crop: cap(s.crop) || '', condition: s.condition });
    render('#history-detail', `<h3>${esc(t('checkFrom', 'Check from {date}', { date: fmtDate(s.timestamp) }))}</h3>` + resultCard({
      tone: s.status === 'inconclusive' ? 'unknown' : healthy ? 'ok' : 'danger', verdict, sure: s.uncertainty_level, badges: ['model'],
      details: `<dl class="kv">
          <dt>${esc(t('confidence', 'Computer\'s confidence'))}</dt><dd>${pct(s.confidence)}</dd>
          <dt>Crop / stage</dt><dd>${esc(cap(s.crop) || '-')} / ${esc(cap(s.growth_stage) || '-')}</dd>
          <dt>${esc(t('affectedArea', 'Leaf area affected'))}</dt><dd>${s.affected_area_percent != null ? `${s.affected_area_percent}% (${esc(t('estimateWord', 'estimate'))})` : '-'}</dd>
          <dt>${esc(t('leafScore', 'Leaf health score'))}</dt><dd>${s.health_score ?? '-'}</dd>
          <dt>Plant Health Score</dt><dd>${s.plant_health_score ?? '-'}</dd>
          <dt>Model</dt><dd>${esc(s.model_version)}</dd></dl>
        ${s.uncertainty_message ? `<p class="small-print">${esc(s.uncertainty_message)}</p>` : ''}
        <div class="img-pair">
          ${photo ? `<figure><img src="${photo}" alt="Leaf photo"><figcaption>${esc(t('yourPhoto', 'Your photo'))}</figcaption></figure>` : ''}
          ${cam ? `<figure><img src="${cam}" alt="${esc(t('whereProblem', 'Where the problem is'))}"><figcaption>${esc(t('whereProblem', 'Where the problem is'))}</figcaption></figure>` : ''}
        </div>
        ${plantHealthBlock(s.plant_health)}${treatmentBlock(s.treatment)}`,
    }));
    $('#history-detail').scrollIntoView({ behavior: 'smooth', block: 'start' });
  } catch (err) {
    render('#history-detail', friendlyErrorBox(err));
  }
}
