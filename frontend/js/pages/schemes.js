import { $, $$, esc, icon, render, levelBadge, openDialog, closeDialog, toast } from '../ui.js';
import { SCHEMES, ELIGIBILITY_QUESTIONS } from '../schemes-data.js';

let category = 'All';
let step = 0;
let answers = {};

const CATEGORY_ICONS = {
  All: 'layout-grid', Insurance: 'shield', Subsidy: 'badge-indian-rupee', Credit: 'landmark', Irrigation: 'droplets',
  Market: 'store', Organic: 'leaf', Pension: 'hand-coins', Horticulture: 'apple', Dairy: 'milk', Climate: 'cloud-sun-rain',
};

export function init() {
  const cats = ['All', ...new Set(SCHEMES.map((s) => s.category))];
  render('#scheme-categories', cats.map((c) => `<button type="button" class="chip" data-cat="${esc(c)}" aria-pressed="${c === 'All'}">${esc(c)}</button>`).join(''));
  $('#scheme-categories').addEventListener('click', (e) => {
    const b = e.target.closest('[data-cat]');
    if (!b) return;
    category = b.dataset.cat;
    $$('#scheme-categories [data-cat]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    renderList();
  });
  $('#scheme-search').addEventListener('input', renderList);
  $('#eligibility-start').addEventListener('click', startEligibility);
  $('#eligibility-close').addEventListener('click', () => closeDialog($('#eligibility-modal')));
  $('#eligibility-prev').addEventListener('click', () => { if (step > 0) { step--; renderQuestion(); } });
  $('#eligibility-next').addEventListener('click', next);
  $('#eligibility-questions').addEventListener('change', (e) => {
    const q = ELIGIBILITY_QUESTIONS[step];
    if (q.type === 'multi') answers[q.id] = $$('#eligibility-questions input:checked').map((i) => i.value);
    else answers[q.id] = e.target.value;
  });
  renderList();
}

export function show() {}

function renderList() {
  const q = $('#scheme-search').value.trim().toLowerCase();
  const list = SCHEMES.filter((s) => (category === 'All' || s.category === category) && (!q ||
    [s.name, s.nameHindi, s.description, s.ministry, ...s.benefits].some((x) => String(x).toLowerCase().includes(q))));
  $('#scheme-count').textContent = list.length;
  render('#schemes-grid', list.length ? list.map((s) => `
    <article class="card">
      <p>${levelBadge('neutral', s.category)}</p>
      <h3 class="card-title">${icon(CATEGORY_ICONS[s.category] || 'file-text')}${esc(s.name)}</h3>
      <p class="muted" lang="hi">${esc(s.nameHindi)}</p>
      <p>${esc(s.description)}</p>
      <details><summary><strong>Benefits, eligibility and documents</strong></summary>
        <h4 style="margin-top:0.75rem;">Benefits</h4><ul>${s.benefits.map((b) => `<li>${esc(b)}</li>`).join('')}</ul>
        <h4>Who can apply</h4><ul>${s.eligibility.map((b) => `<li>${esc(b)}</li>`).join('')}</ul>
        <h4>Documents</h4><ul>${s.documents.map((b) => `<li>${esc(b)}</li>`).join('')}</ul>
      </details>
      <div class="row" style="margin-top:0.75rem;"><span>${icon('phone')} Helpline: ${esc(s.helpline)}</span>
        <a class="btn btn-secondary btn-sm" href="${esc(s.applyLink)}" target="_blank" rel="noopener noreferrer">Official website ${icon('external-link')}</a></div>
    </article>`).join('') : `<div class="card empty">${icon('search-x')}<p>No schemes match your search.</p></div>`);
}

function startEligibility() {
  step = 0;
  answers = {};
  $('#eligibility-footer').classList.remove('hidden');
  renderQuestion();
  openDialog($('#eligibility-modal'));
}

function renderQuestion() {
  const q = ELIGIBILITY_QUESTIONS[step];
  $('#eligibility-progress').innerHTML = ELIGIBILITY_QUESTIONS.map((_, i) => `<span class="${i <= step ? 'done' : ''}"></span>`).join('');
  const type = q.type === 'multi' ? 'checkbox' : 'radio';
  const current = answers[q.id];
  render('#eligibility-questions', `<fieldset style="border:0;padding:0;margin:0;"><legend><h3>${esc(q.question)}</h3><p class="muted">Question ${step + 1} of ${ELIGIBILITY_QUESTIONS.length}</p></legend>
    <div class="option-list">${q.options.map((o) => `<label><input type="${type}" name="elig-${esc(q.id)}" value="${esc(o.value)}"
      ${(Array.isArray(current) ? current.includes(o.value) : current === o.value) ? 'checked' : ''}>${esc(o.label)}</label>`).join('')}</div></fieldset>`);
  $('#eligibility-prev').classList.toggle('hidden', step === 0);
  $('#eligibility-next').textContent = step === ELIGIBILITY_QUESTIONS.length - 1 ? 'See results' : 'Next';
}

function next() {
  const q = ELIGIBILITY_QUESTIONS[step];
  const a = answers[q.id];
  if (!a || (Array.isArray(a) && !a.length)) return toast('Please choose an answer to continue.', 'error');
  if (step < ELIGIBILITY_QUESTIONS.length - 1) { step++; renderQuestion(); } else results();
}

// Simplified screening rules from the original app. Final eligibility is decided by the scheme authority.
function results() {
  const a = answers;
  const interestMap = { credit: ['kcc', 'aif', 'acabc'], insurance: ['pmfby'], subsidy: ['pmkisan', 'soil', 'smam', 'nfsm', 'pmfme', 'rkvy'],
    irrigation: ['pmksy'], organic: ['pkvy', 'gobar'], pension: ['pmkmy'] };
  const scored = SCHEMES.map((s) => {
    let eligible = true; const reasons = []; let score = 0;
    // PM-KISAN: no land-size ceiling since June 2019 (only exclusion criteria), so it is not filtered on land size.
    if (s.id === 'pmkmy') {
      if (!['18-30', '30-40'].includes(a.age)) { eligible = false; reasons.push('Entry age must be 18-40 years'); }
      if (['large', 'medium'].includes(a.land_size)) { eligible = false; reasons.push('Only for land up to 2 hectares'); }
    }
    if (s.id === 'kcc' && a.farmer_type === 'landless') { eligible = false; reasons.push('Needs cultivation as owner, tenant or sharecropper'); }
    if (['marginal', 'small'].includes(a.land_size)) score += 10;
    (a.interests || []).forEach((i) => { if (interestMap[i]?.includes(s.id)) score += 30; });
    return { s, eligible, reasons, score };
  }).sort((x, y) => (y.eligible - x.eligible) || (y.score - x.score));
  const eligible = scored.filter((r) => r.eligible);
  $('#eligibility-progress').innerHTML = '';
  $('#eligibility-footer').classList.add('hidden');
  render('#eligibility-questions', `<h3>${eligible.length} schemes may apply to you</h3>
    <p class="muted">This is a simplified screening, not an official decision. Check the official website or your agriculture office before applying.</p>
    <ul class="list-plain">${scored.slice(0, 10).map((r) => `<li><div class="row"><div class="spacer"><strong>${esc(r.s.name)}</strong>
      ${r.score >= 30 ? levelBadge('ok', 'Matches your interest') : ''}${r.reasons.length ? `<p class="muted text-sm">${esc(r.reasons.join('; '))}</p>` : ''}</div>
      ${r.eligible ? `<a class="btn btn-secondary btn-sm" href="${esc(r.s.applyLink)}" target="_blank" rel="noopener noreferrer">Website</a>` : levelBadge('danger', 'Likely not eligible')}</div></li>`).join('')}</ul>
    <div class="form-actions"><button class="btn btn-primary" type="button" data-close-dialog>Close</button></div>`);
}
