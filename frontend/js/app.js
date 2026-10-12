// AgriVerse frontend entry point: navigation, help, first-time guide, session restore, shared data.
// Routes are "#/<page>" or "#/<page>/<step>"; every step is its own history entry, so Back (the header button
// or the browser's) always returns to the previous step.
import { api, checkHealth } from './api.js';
import { session, prefs, on, emit } from './state.js';
import { $, $$, esc, icon, refreshIcons, render, options, STATES, cap, openDialog, closeDialog, BASIS, speak, updateReadAloud } from './ui.js';
import { t, applyTranslations } from './i18n.js';

import * as home from './pages/home.js';
import * as records from './pages/records.js';
import * as account from './pages/account.js';
import * as disease from './pages/disease.js';
import * as soil from './pages/soil.js';
import * as weather from './pages/weather.js';
import * as crops from './pages/crops.js';
import * as cycles from './pages/cycles.js';
import * as profit from './pages/profit.js';
import * as market from './pages/market.js';
import * as schemes from './pages/schemes.js';
import * as equipment from './pages/equipment.js';
import * as inputs from './pages/inputs.js';
import * as storage from './pages/storage.js';
import * as complaints from './pages/complaints.js';
import * as admin from './pages/admin.js';
import * as start from './pages/start.js';

export { t };

// group: 'main' = the five home tiles (and home itself); everything else is reached from "More".
const PAGE_LIST = [
  { id: 'home', icon: 'house', key: 'navHome', label: 'Home', module: home, group: 'main' },
  { id: 'disease', icon: 'scan-search', key: 'tilePlant', label: 'Check my plant', module: disease, group: 'main' },
  { id: 'soil', icon: 'flask-conical', key: 'tileSoil', label: 'Soil and fertilizer', module: soil, group: 'main' },
  { id: 'weather', icon: 'cloud-sun', key: 'tileWeather', label: 'Weather', module: weather, group: 'main' },
  { id: 'crops', icon: 'sprout', key: 'tileGrow', label: 'What to grow', module: crops, group: 'main' },
  { id: 'market', icon: 'indian-rupee', key: 'tileMarket', label: 'Market prices', module: market, group: 'main' },
  { id: 'records', icon: 'clipboard-list', key: 'myRecords', label: 'My records', module: records, group: 'tools' },
  { id: 'profit', icon: 'calculator', key: 'profitTool', label: 'Yield and profit', module: profit, group: 'tools' },
  { id: 'cycles', icon: 'calendar-range', key: 'cropCycles', label: 'Crop cycles', module: cycles, group: 'services', access: 'verified' },
  { id: 'schemes', icon: 'landmark', key: 'govtSchemes', label: 'Govt schemes', module: schemes, group: 'services', access: 'verified' },
  { id: 'complaints', icon: 'message-square-warning', key: 'complaints', label: 'Complaints', module: complaints, group: 'services', access: 'verified' },
  { id: 'equipment', icon: 'tractor', key: 'equipment', label: 'Equipment rental', module: equipment, group: 'services', access: 'verified' },
  { id: 'inputs', icon: 'shopping-basket', key: 'inputs', label: 'Farm inputs', module: inputs, group: 'services', access: 'verified' },
  { id: 'storage', icon: 'warehouse', key: 'storage', label: 'Storage', module: storage, group: 'services', access: 'verified' },
  { id: 'account', icon: 'user-round', key: 'account', label: 'Account', module: account, group: 'account' },
  { id: 'admin', icon: 'shield-check', key: 'adminPortal', label: 'Officer dashboard', module: admin, group: 'account', adminOnly: true },
  { id: 'start', icon: 'repeat', key: 'changeMode', label: 'Change how I use AgriVerse', module: start, group: 'account' },
];
const PAGES = Object.fromEntries(PAGE_LIST.map((p) => [p.id, p]));
export const NAV = PAGE_LIST;

// Verified-only services are listed for farmer accounts (marked when not yet verified); guests and home growers
// do not see them. The server enforces access on every request regardless.
function listed(p) {
  if (p.adminOnly) return session.isAdmin;
  if (p.access === 'verified') return session.isFarmerAccount;
  return true;
}

// ---------------------------------------------------------------- shared reference data
export const ref = { crops: [], diseaseInfo: null, fertCrops: [] };

async function loadReference() {
  const [cropsRef, info, fert] = await Promise.allSettled([
    api.get('/crop/reference'), api.get('/disease/info'), api.get('/fertilizer/crops'),
  ]);
  if (cropsRef.status === 'fulfilled') ref.crops = Object.keys(cropsRef.value.crops).sort();
  if (info.status === 'fulfilled') ref.diseaseInfo = info.value;
  if (fert.status === 'fulfilled') ref.fertCrops = fert.value.crops;
  emit('ref:loaded', ref);
}

// ---------------------------------------------------------------- "More" sheet
function navLink(href, ic, key, label, extra = '', nav = '') {
  return `<li><a href="${href}"${nav ? ` data-nav="${nav}"` : ''}>${icon(ic)}<span><span data-i18n="${key}">${esc(t(key, label))}</span>${extra}</span></a></li>`;
}

function buildNav() {
  const groups = [];
  const tools = [];
  if (session.loggedIn) tools.push(navLink('#/disease/history', 'history', 'myPlantChecks', 'My plant checks'));
  tools.push(...PAGE_LIST.filter((p) => p.group === 'tools').map((p) =>
    navLink(`#/${p.id}`, p.icon, p.id === 'records' && !session.loggedIn ? 'recentResults' : p.key,
      p.id === 'records' && !session.loggedIn ? 'Recent results' : p.label, '', p.id)));
  groups.push(['moreTools', 'Other tools', tools]);

  const services = PAGE_LIST.filter((p) => p.group === 'services' && listed(p)).map((p) => navLink(`#/${p.id}`, p.icon, p.key, p.label,
    session.isVerifiedFarmer ? '' : ` <span class="lock-note">(${esc(t('needsVerification', 'needs verification'))})</span>`, p.id));
  if (services.length) groups.push(['moreServices', 'Farmer services', services]);

  const acct = [];
  acct.push(navLink('#/account', 'user-round', session.loggedIn ? 'account' : 'logInOrRegister', session.loggedIn ? 'Account' : 'Log in or register', '', 'account'));
  if (session.isAdmin) acct.push(navLink('#/admin', 'shield-check', 'adminPortal', 'Officer dashboard', '', 'admin'));
  if (!session.loggedIn) acct.push(navLink('#/start', 'repeat', 'changeMode', 'Change how I use AgriVerse', '', 'start'));
  acct.push(`<li><button type="button" class="nav-button" id="more-guide">${icon('book-open')}<span data-i18n="showGuide">${esc(t('showGuide', 'Show the guide again'))}</span></button></li>`);
  groups.push(['moreAccount', 'Account', acct]);

  render('#sheet-nav', groups.map(([key, label, items]) =>
    `<p class="nav-group-label" data-i18n="${key}">${esc(t(key, label))}</p><ul class="nav-list">${items.join('')}</ul>`).join(''));
  $('#more-guide').addEventListener('click', () => { closeSheet(); openGuide(); });
  markCurrent(currentRoute().id);
}

// ---------------------------------------------------------------- routing
function currentRoute() {
  const [path] = location.hash.replace(/^#\/?/, '').split('?');
  const [id, step = ''] = path.split('/');
  return PAGES[id] ? { id, step } : { id: 'home', step: '' };
}

function markCurrent(id) {
  $$('[data-nav]').forEach((a) => {
    if (a.dataset.nav === id) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  const inMore = PAGES[id]?.group && PAGES[id].group !== 'main';
  if (inMore) $('#more-btn').setAttribute('aria-current', 'page'); else $('#more-btn').removeAttribute('aria-current');
}

// Why a verified-only page is closed for this visitor, and what they can do about it.
function lockedReason(page) {
  const u = session.user;
  const label = t(page.key, page.label);
  const register = '<a class="btn btn-primary" href="#/account?register=farmer">Create a farmer account</a>';
  const toAccount = '<a class="btn btn-primary" href="#/account">Go to verification</a>';
  const home = '<a class="btn btn-ghost" href="#/home">Back to home</a>';
  if (!session.loggedIn) return [`${label} is for farmers with a verified account. Create a free farmer account, then send your soil health card for review by your district officer.`, register + home];
  if (session.isAdmin) return ['Officer accounts do not use farmer features. Use the Officer dashboard.', '<a class="btn btn-primary" href="#/admin">Officer dashboard</a>'];
  if (session.isHomeGrower) return [`${label} is for farmers with a verified account. Your account is a home grower account, so plant check, soil, weather, crop and market tools stay available to you.`, home];
  if (u.verification_status === 'pending') return [`Your soil health card is waiting for review by your district officer. ${label} opens once it is approved.`, home];
  if (u.verification_status === 'rejected') return ['Your verification was not approved. See the officer\'s note in Account and send your soil health card again.', toAccount + home];
  return [`${label} opens after your soil health card is reviewed. Send it for review in Account.`, toAccount + home];
}

function showOnly(sectionId) {
  $$('.page').forEach((s) => s.classList.toggle('active', s.id === sectionId));
}

// First visit without an account and without a deep link: show the entry choice.
function needsEntryChoice() {
  return !session.loggedIn && !prefs.entryChoice && ['', '#', '#/'].includes(location.hash);
}

// Each hash change that the browser adds to history gets a depth number, so Back knows whether there is
// an earlier AgriVerse step to return to (otherwise it goes Home).
let depth = 0;
function trackDepth() {
  const st = history.state;
  if (st && typeof st.agriDepth === 'number') depth = st.agriDepth;
  else { depth += 1; history.replaceState({ agriDepth: depth }, ''); }
}

let shownKey = null;
async function route() {
  if (needsEntryChoice()) return go('start', { replace: true });
  const { id, step } = currentRoute();
  const page = PAGES[id];
  markCurrent(id);
  closeSheet();
  document.title = `${t(page.key, page.label)} - AgriVerse`;
  $('#back-btn').classList.toggle('hidden', id === 'home');
  const key = `${id}/${step}`;
  const isNew = shownKey !== key;
  shownKey = key;
  if (isNew) window.scrollTo(0, 0);
  if (page.access === 'verified' && !session.isVerifiedFarmer) {
    const [message, actions] = lockedReason(page);
    $('#locked-page-name').textContent = t(page.key, page.label);
    $('#locked-message').textContent = message;
    render('#locked-actions', actions);
    showOnly('page-locked');
    return;
  }
  showOnly(`page-${id}`);
  if (isNew) $('#main').focus({ preventScroll: true });
  try {
    await page.module.show?.(step);
  } catch (e) {
    console.error(e);
  }
  if (id === 'home' && !prefs.guideDone) openGuide();
}

// go('soil/result') adds a history entry; go(x, {replace: true}) is for automatic redirects so that Back
// never lands on a screen that immediately redirects again.
export function go(path, { replace = false } = {}) {
  const hash = `#/${path}`;
  if (location.hash === hash) return route();
  if (replace) {
    history.replaceState({ agriDepth: depth }, '', hash);
    return route();
  }
  location.hash = hash;
}

function goBack() {
  if (depth > 1) history.back();
  else go('home', { replace: true });
}

function openSheet() {
  buildNav();
  $('#more-sheet').classList.add('open');
  $('#sheet-backdrop').classList.add('open');
  $('#more-btn').setAttribute('aria-expanded', 'true');
  $('#more-close').focus();
}
function closeSheet() {
  $('#more-sheet').classList.remove('open');
  $('#sheet-backdrop').classList.remove('open');
  $('#more-btn').setAttribute('aria-expanded', 'false');
}

// ---------------------------------------------------------------- help (a short tip and an example per screen)
const HELP = {
  home: ['helpHomeTip', 'Tap the big button for what you need. Everything else is under More.', 'helpHomeEx', 'Leaves have spots? Tap "Check my plant".'],
  disease: ['helpPlantTip', 'Photograph one leaf up close, in daylight, filling most of the photo.', 'helpPlantEx', 'Hold one tomato leaf on your palm and take the photo from a hand\'s length away.'],
  'disease/crop': ['helpPlantCropTip', 'Choosing the plant lets the app warn you when the photo does not match. "Not sure" is fine.', 'helpPlantCropEx', 'A tomato leaf: choose Tomato. A plant that is not in the list: keep "Not sure".'],
  'disease/result': ['helpResultTip', 'Read the first line, then what to do next. Tap "See more details" for everything else.', 'helpResultEx', 'Tap a small label like "Computer guess" to see what it means.'],
  soil: ['helpSoilTip', 'Upload your Soil Health Card as a PDF or a clear photo. You can also type the numbers yourself.', 'helpSoilEx', 'Take the photo flat, in good light, with all the numbers readable.'],
  'soil/values': ['helpSoilValuesTip', 'Check each number against your card. Leave a box empty if it is not on your card.', 'helpSoilValuesEx', 'If your card says "Available N 240 kg/ha", type 240 in Nitrogen.'],
  'soil/result': ['helpSoilResultTip', 'First see what your soil is low in, then choose your crop for a fertilizer plan.', 'helpSoilResultEx', 'Low in nitrogen and growing wheat? Choose Wheat and tap "Get fertilizer plan".'],
  weather: ['helpWeatherTip', 'The first line tells you the most important weather news for the next 7 days.', 'helpWeatherEx', 'Planning to spray? Look for "Good day to spray".'],
  crops: ['helpGrowTip', 'Answer one or two questions and you get up to three crops that suit this season.', 'helpGrowEx', 'Only rain and black soil in the monsoon? The app lists crops that need little water.'],
  market: ['helpMarketTip', 'Choose a crop to see its price per quintal. The label says if it is today\'s mandi price or a reference price.', 'helpMarketEx', 'A quintal is 100 kg.'],
  default: ['helpDefaultTip', 'Use Back to return to the previous step, Home for the five main tools, and More for everything else.', 'helpDefaultEx', 'Lost? Tap Home.'],
};

function openHelp() {
  const { id, step } = currentRoute();
  const [tk, tip, ek, ex] = HELP[`${id}/${step}`] || HELP[id] || HELP.default;
  $('#help-tip').textContent = t(tk, tip);
  $('#help-example').textContent = t(ek, ex);
  openDialog($('#help-dialog'));
}

// ---------------------------------------------------------------- first-time guide (3 cards, skippable)
const GUIDE = [
  ['layout-grid', 'guideTitle1', 'Pick what you need', 'guideText1', 'Tap one of the five big buttons on the home screen.'],
  ['list-ordered', 'guideTitle2', 'One question at a time', 'guideText2', 'Answer one simple question per screen. Back takes you to the previous step.'],
  ['circle-help', 'guideTitle3', 'Help is always there', 'guideText3', 'Help and More are at the bottom of every screen. Tap a small label such as "Estimate" to see what it means.'],
];
let guideStep = 0;

function renderGuide() {
  const [ic, tk, title, xk, text] = GUIDE[guideStep];
  $('#guide-step').textContent = t('stepOf', 'Step {n} of {total}', { n: guideStep + 1, total: GUIDE.length });
  render('#guide-icon', icon(ic));
  $('#guide-title').textContent = t(tk, title);
  $('#guide-text').textContent = t(xk, text);
  $('#guide-next').textContent = guideStep === GUIDE.length - 1 ? t('done', 'Start') : t('next', 'Next');
}

export function openGuide() {
  const dlg = $('#guide-dialog');
  if (dlg.open) return;
  guideStep = 0;
  renderGuide();
  openDialog(dlg);
}

function finishGuide() {
  prefs.guideDone = true;
  closeDialog($('#guide-dialog'));
}

// ---------------------------------------------------------------- session-dependent UI
export function applyAuthVisibility() {
  const loggedIn = session.loggedIn;
  $$('[data-auth-only]').forEach((el) => el.classList.toggle('hidden', !loggedIn));
  $$('[data-guest-only]').forEach((el) => el.classList.toggle('hidden', loggedIn));
  fillLandSelects();
}

export function fillLandSelects() {
  $$('select[data-land-select]').forEach((sel) => {
    const empty = sel.dataset.allowEmpty;
    const current = sel.value || session.activeLandId || '';
    const lands = session.lands.map((l) => [l.land_id, `${l.name || 'Land'} - ${l.area} acres${l.location ? `, ${l.location}` : ''}`]);
    if (!lands.length && empty === undefined) {
      sel.innerHTML = '<option value="">No lands yet - add one in Account</option>';
      return;
    }
    sel.innerHTML = options(lands, { selected: current, empty: empty ?? null });
    if (empty !== undefined && !current) sel.value = '';
  });
}

export async function refreshLands() {
  if (!session.loggedIn) { session.lands = []; return []; }
  const { lands } = await api.get('/farmer/land/mine');
  session.setLands(lands);
  fillLandSelects();
  emit('lands:changed', lands);
  return lands;
}

async function restoreSession() {
  // A stored token is restored on reload and verified with the server.
  if (!session.token) { session.clear(); return; }
  try {
    const me = await api.get('/auth/me');
    session.setUser(me);
    await refreshLands();
  } catch (e) {
    if (e.status === 401 || e.status === 403) session.clear();
    // network error: keep the stored session; calls will show their own errors
  }
}

export function onAuthChanged() {
  buildNav();
  applyAuthVisibility();
  emit('auth:changed', session.user);
}

// The status pill is shown only when the server cannot be reached.
async function backendStatus() {
  const ok = await checkHealth();
  const el = $('#backend-status');
  el.classList.toggle('hidden', ok);
  el.classList.toggle('offline', !ok);
  el.querySelector('.txt').textContent = ok ? '' : t('serverOffline', 'No connection to AgriVerse');
}

// ---------------------------------------------------------------- boot
async function init() {
  trackDepth();
  $$('select[data-states]').forEach((sel) => {
    sel.innerHTML = options(STATES, { empty: sel.dataset.allowEmpty ?? 'Select state' });
  });
  $$('.lang-select').forEach((sel) => {
    sel.value = prefs.lang;
    sel.addEventListener('change', () => {
      prefs.lang = sel.value;
      applyTranslations();
      buildNav();
      if ($('#guide-dialog').open) renderGuide();
      if (currentRoute().id !== 'start') route(); // re-render dynamic text in the new language
      updateReadAloud();
    });
  });

  $('#back-btn').addEventListener('click', goBack);
  $('#help-btn').addEventListener('click', openHelp);
  $('#more-btn').addEventListener('click', openSheet);
  $('#more-close').addEventListener('click', closeSheet);
  $('#sheet-backdrop').addEventListener('click', closeSheet);
  $('#guide-skip').addEventListener('click', finishGuide);
  $('#guide-next').addEventListener('click', () => {
    if (guideStep < GUIDE.length - 1) { guideStep += 1; renderGuide(); } else finishGuide();
  });
  $('#guide-dialog').addEventListener('cancel', () => { prefs.guideDone = true; });
  $('#help-guide-link').addEventListener('click', (e) => { e.preventDefault(); closeDialog($('#help-dialog')); openGuide(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeSheet(); });
  document.addEventListener('click', (e) => {
    const closer = e.target.closest('[data-close-dialog]');
    if (closer) closer.closest('dialog')?.close();
    const badge = e.target.closest('[data-basis]');
    if (badge && BASIS[badge.dataset.basis]) {
      const [k, label, xk, text] = BASIS[badge.dataset.basis];
      $('#basis-title').textContent = t(k, label);
      $('#basis-text').textContent = t(xk, text);
      openDialog($('#basis-dialog'));
    }
    const reader = e.target.closest('[data-read-aloud]');
    if (reader) speak(reader.closest('[data-speak]')?.dataset.speak);
  });
  if ('speechSynthesis' in window) window.speechSynthesis.addEventListener?.('voiceschanged', () => updateReadAloud());
  window.addEventListener('hashchange', () => { trackDepth(); route(); });
  window.addEventListener('auth:expired', () => {
    onAuthChanged();
    import('./ui.js').then(({ toast }) => toast(t('errExpired', 'Your session has ended. Please log in again.'), 'error'));
  });

  for (const p of PAGE_LIST) p.module.init?.();
  applyTranslations();
  buildNav();
  applyAuthVisibility();
  refreshIcons();

  backendStatus();
  setInterval(backendStatus, 60000);
  await restoreSession();
  onAuthChanged();
  loadReference();
  route();
}

on('lands:changed', () => fillLandSelects());
export { cap };

init();
