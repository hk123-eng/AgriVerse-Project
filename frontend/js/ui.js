// Shared UI helpers. All dynamic text goes through esc() before it is put into innerHTML.
import { t } from './i18n.js';
import { prefs } from './state.js';

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

export function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

export function icon(name, extra = '') {
  return `<i data-lucide="${esc(name)}" aria-hidden="true" ${extra}></i>`;
}

export function refreshIcons(root) {
  if (window.lucide) window.lucide.createIcons({ attrs: { 'aria-hidden': 'true' }, ...(root ? { root } : {}) });
}

export function render(el, html) {
  const target = typeof el === 'string' ? $(el) : el;
  target.innerHTML = html;
  refreshIcons(target);
  updateReadAloud(target);
  return target;
}

export function cap(s) {
  s = String(s ?? '');
  return s ? s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, ' ') : '';
}

export function fmtNum(n, digits = 0) {
  if (n === null || n === undefined || Number.isNaN(n)) return '-';
  return Number(n).toLocaleString('en-IN', { maximumFractionDigits: digits, minimumFractionDigits: 0 });
}

export function fmtRs(n) {
  return n === null || n === undefined ? '-' : `Rs ${fmtNum(Math.round(n))}`;
}

export function fmtDate(iso) {
  if (!iso) return '-';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
}

export function today() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

// ---------------------------------------------------------------- feedback

export function toast(message, type = 'info') {
  const region = $('#toast-region');
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  const name = type === 'error' ? 'circle-alert' : type === 'success' ? 'circle-check' : 'info';
  el.innerHTML = `${icon(name)}<div>${esc(message)}</div>`;
  region.appendChild(el);
  refreshIcons(el);
  setTimeout(() => el.remove(), type === 'error' ? 7000 : 4500);
}

export function notice(type, title, body = '') {
  const name = type === 'error' ? 'circle-alert' : type === 'success' ? 'circle-check' : 'info';
  const cls = type === 'error' ? 'notice notice-error' : type === 'success' ? 'notice notice-success' : 'notice';
  return `<div class="${cls}" role="${type === 'error' ? 'alert' : 'status'}">${icon(name)}<div>${title ? `<p class="notice-label">${esc(title)}</p>` : ''}${body}</div></div>`;
}

export function errorBox(err, title = 'Something went wrong') {
  return notice('error', title, `<p>${esc(err?.message || String(err))}</p>`);
}

export function basis(text, label = 'How this was calculated') {
  return text ? `<p class="basis"><strong>${esc(label)}:</strong> ${esc(text)}</p>` : '';
}

export async function busy(button, fn, label = 'Working...') {
  if (!button) return fn();
  const original = button.innerHTML;
  button.disabled = true;
  button.setAttribute('aria-busy', 'true');
  button.innerHTML = `<span class="spinner" aria-hidden="true"></span><span>${esc(label)}</span>`;
  try {
    return await fn();
  } finally {
    button.disabled = false;
    button.removeAttribute('aria-busy');
    button.innerHTML = original;
    refreshIcons(button);
  }
}

// ---------------------------------------------------------------- badges (shape + text, never color alone)

export function levelBadge(level, text) {
  const l = String(level || '').toLowerCase();
  let cls = 'badge-neutral', name = 'circle-dot';
  if (['high', 'severe', 'deficient', 'danger', 'diseased', 'loss likely', 'declined', 'expired'].includes(l)) { cls = 'badge-danger'; name = 'octagon-alert'; }
  else if (['medium', 'moderate', 'warning', 'attention', 'requested', 'pending', 'in-progress', 'loss possible', 'inconclusive'].includes(l)) { cls = 'badge-neutral'; name = 'triangle-alert'; }
  else if (['low', 'mild', 'ok', 'healthy', 'good', 'sufficient', 'accepted', 'resolved', 'adequate', 'normal'].includes(l)) { cls = 'badge-ok'; name = 'circle-check'; }
  return `<span class="badge ${cls}">${icon(name)}${esc(text ?? cap(level))}</span>`;
}

export function riskBadge(level) {
  return levelBadge(level, `${cap(level)} risk`);
}

export function meter(value, max = 100, kind = '') {
  const pct = Math.max(0, Math.min(100, (value / max) * 100));
  return `<div class="meter ${kind}" role="img" aria-label="${esc(Math.round(value))} out of ${max}"><span style="width:${pct}%"></span></div>`;
}

// ---------------------------------------------------------------- forms

export class FormError extends Error {
  constructor(message) {
    super(message);
    this.name = 'FormError';
  }
}

// Read a form, validating required and numeric fields. Never substitutes defaults.
export function readForm(form, { numbers = [], required = [] } = {}) {
  const data = {};
  const missing = [];
  form.querySelectorAll('[aria-invalid]').forEach((el) => el.removeAttribute('aria-invalid'));
  for (const el of form.elements) {
    if (!el.name || el.type === 'file' || el.type === 'submit' || el.type === 'button') continue;
    if (el.type === 'radio' && !el.checked) continue;
    let v = el.type === 'checkbox' ? el.checked : el.value.trim();
    const isRequired = el.required || required.includes(el.name);
    if (isRequired && (v === '' || v === null)) {
      missing.push(labelFor(el));
      el.setAttribute('aria-invalid', 'true');
      continue;
    }
    if (numbers.includes(el.name) && v !== '') {
      const n = Number(v);
      if (!Number.isFinite(n)) { missing.push(`${labelFor(el)} (not a number)`); el.setAttribute('aria-invalid', 'true'); continue; }
      v = n;
    }
    data[el.name] = v;
  }
  if (missing.length) {
    const first = form.querySelector('[aria-invalid="true"]');
    if (first) first.focus();
    throw new FormError(`Please fill in: ${missing.join(', ')}`);
  }
  return data;
}

function labelFor(el) {
  const lab = el.id && document.querySelector(`label[for="${el.id}"]`);
  return (lab ? lab.textContent : el.name).replace('*', '').trim();
}

export function showFormError(el, err) {
  const target = typeof el === 'string' ? $(el) : el;
  if (target) target.textContent = err ? (err.message || String(err)) : '';
}

export function options(list, { selected = '', empty = null } = {}) {
  const opts = list.map((o) => {
    const [value, label] = Array.isArray(o) ? o : [o, cap(o)];
    return `<option value="${esc(value)}" ${String(value) === String(selected) ? 'selected' : ''}>${esc(label)}</option>`;
  });
  return (empty !== null ? `<option value="">${esc(empty)}</option>` : '') + opts.join('');
}

export function openDialog(dlg) {
  if (typeof dlg.showModal === 'function') dlg.showModal();
  else dlg.setAttribute('open', '');
}
export function closeDialog(dlg) {
  if (typeof dlg.close === 'function') dlg.close();
  else dlg.removeAttribute('open');
}

export const STATES = ['Andhra Pradesh', 'Assam', 'Bihar', 'Chhattisgarh', 'Gujarat', 'Haryana', 'Himachal Pradesh', 'Jharkhand',
  'Karnataka', 'Kerala', 'Madhya Pradesh', 'Maharashtra', 'Odisha', 'Punjab', 'Rajasthan', 'Tamil Nadu', 'Telangana',
  'Uttar Pradesh', 'Uttarakhand', 'West Bengal'];

// ---------------------------------------------------------------- simplified result card
// Every function answers with the same card: a one-sentence verdict, one or two lines on what to do next,
// small tappable honesty badges, an optional fixed safety line, and "See more details" holding everything else.

export const BASIS = {
  estimate: ['badgeEstimate', 'Estimate', 'explainEstimate', 'An approximate figure from a formula or reference ranges. The real result on your farm can be different.'],
  rule: ['badgeRule', 'Rule-based', 'explainRule', 'Worked out with fixed rules from farming guidelines, not measured on your farm.'],
  live: ['badgeLive', 'Live data', 'explainLive', 'Fetched just now from an outside data service.'],
  reference: ['badgeReference', 'Reference data', 'explainReference', 'Taken from published reference tables. It is not today\'s price or condition.'],
  model: ['badgeModel', 'Computer guess', 'explainModel', 'A computer model\'s best guess from your photo or numbers. It can be wrong, so check with an expert before acting.'],
};

export function basisBadge(kind) {
  const [key, label] = BASIS[kind];
  return `<button type="button" class="basis-badge" data-basis="${esc(kind)}" aria-haspopup="dialog">${icon('info')}<span>${esc(t(key, label))}</span></button>`;
}

const SAFETY = {
  pesticide: ['safetyPesticide', 'Before using any pesticide, read the product label and ask your local Krishi Vigyan Kendra (KVK).'],
  fertilizer: ['safetyFertilizer', 'Fertilizer amounts are general guides. Confirm them with your local Krishi Vigyan Kendra (KVK) or soil lab.'],
  home: ['safetyHome', 'At home, try the garden options first. Use only products labelled for home gardens, follow the label and keep children and pets away.'],
};

const TONES = { ok: 'circle-check', warn: 'triangle-alert', danger: 'octagon-alert', neutral: 'info', unknown: 'circle-help' };

// sureLevel: 'high' | 'medium' | 'low' (shown as words, never as colour alone)
export function sureBadge(level) {
  if (!level) return '';
  const word = { high: t('sureHigh', 'High'), medium: t('sureMedium', 'Medium'), low: t('sureLow', 'Low') }[level] || level;
  return `<span class="sure sure-${esc(level)}">${icon(level === 'high' ? 'signal-high' : level === 'medium' ? 'signal-medium' : 'signal-low')}${esc(t('howSure', 'How sure we are'))}: <strong>${esc(word)}</strong></span>`;
}

export function resultCard({ tone = 'neutral', verdict, next = [], badges = [], sure = null, safety = null, details = '', id = '' }) {
  const nextLines = next.filter(Boolean).slice(0, 2);
  const speakText = [verdict, ...nextLines].join(' ');
  return `<article class="result-card tone-${esc(tone)}"${id ? ` id="${esc(id)}"` : ''} data-speak="${esc(speakText)}">
    <p class="result-verdict">${icon(TONES[tone] || 'info')}<strong>${esc(verdict)}</strong></p>
    ${sure ? `<p>${sureBadge(sure)}</p>` : ''}
    ${nextLines.length ? `<div class="result-next"><p class="result-next-label">${esc(t('whatNext', 'What to do next'))}</p>${nextLines.map((l) => `<p>${esc(l)}</p>`).join('')}</div>` : ''}
    <div class="result-actions">${badges.map(basisBadge).join('')}
      <button type="button" class="btn btn-ghost btn-sm read-aloud hidden" data-read-aloud>${icon('volume-2')}<span>${esc(t('readAloud', 'Read aloud'))}</span></button></div>
    ${safety ? `<p class="safety-line">${icon('shield-alert')}<span>${esc(t(SAFETY[safety][0], SAFETY[safety][1]))}</span></p>` : ''}
    ${details ? `<details class="result-details"><summary>${esc(t('seeMore', 'See more details'))}</summary><div class="result-details-body">${details}</div></details>` : ''}
  </article>`;
}

export function stepHint(n, total) {
  return t('stepOf', 'Step {n} of {total}', { n, total });
}

// Plain-language error text for a failed request (the API message is kept when it is already specific).
export function friendlyError(err) {
  if (!err) return '';
  if (err.status === 0) return t('errNetwork', 'No internet connection. Check your connection and try again.');
  if (err.status === 429) return t('errTooMany', 'Too many tries. Please wait a minute and try again.');
  if (err.status === 401) return t('errLogin', 'Please log in to continue.');
  if (err.status >= 500 && err.status !== 503) return t('errServer', 'Something went wrong on our side. Please try again in a moment.');
  return err.message || String(err);
}

export function friendlyErrorBox(err, title) {
  return notice('error', title || t('errTitle', 'That did not work'), `<p>${esc(friendlyError(err))}</p>`);
}

// ---------------------------------------------------------------- read aloud (browser speech API)
// Offered only when this device has a voice for the selected language.

export function voiceFor(lang) {
  if (!('speechSynthesis' in window)) return null;
  const want = String(lang || 'en').toLowerCase();
  return window.speechSynthesis.getVoices().find((v) => v.lang.toLowerCase().replace('_', '-').split('-')[0] === want) || null;
}

export function updateReadAloud(root = document) {
  const ok = Boolean(voiceFor(prefs.lang));
  root.querySelectorAll('[data-read-aloud]').forEach((b) => b.classList.toggle('hidden', !ok));
}

export function speak(text) {
  const voice = voiceFor(prefs.lang);
  if (!voice || !text) return false;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.voice = voice;
  u.lang = voice.lang;
  window.speechSynthesis.speak(u);
  return true;
}
