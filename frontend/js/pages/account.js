import { api } from '../api.js';
import { session, prefs, on } from '../state.js';
import { $, $$, esc, icon, render, readForm, showFormError, busy, toast, cap, FormError, notice, levelBadge, fmtDate } from '../ui.js';
import { onAuthChanged, refreshLands, go } from '../app.js';
import { PARAMS } from './soil.js';

const LANGUAGE_NAMES = { en: 'English', hi: 'हिंदी', mr: 'मराठी', ta: 'தமிழ்', te: 'తెలుగు', kn: 'ಕನ್ನಡ', bn: 'বাংলা', gu: 'ગુજરાતી', pa: 'ਪੰਜਾਬੀ' };

const ACCOUNT_TYPE_NAMES = { farmer: 'Farmer', home_grower: 'Home grower' };
const PLOT_NAMES = { field: 'Field', garden: 'Garden', pot: 'Pots / containers' };
const STATUS_TEXT = { unverified: 'Not verified', pending: 'Waiting for officer review', verified: 'Verified (card reviewed)', rejected: 'Not approved' };

let verifyUpload = null; // {file_path, method} from /soil/extract

// Called from the entry screen: open the register tab with the chosen account type.
export function preselectRegister(type) {
  setTab('register');
  const radio = type === 'home_grower' ? $('#reg-type-home') : $('#reg-type-farmer');
  radio.checked = true;
}

function setTab(name) {
  $$('[data-auth-tab]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.authTab === name)));
  $('#login-form').classList.toggle('hidden', name !== 'login');
  $('#register-form').classList.toggle('hidden', name !== 'register');
}

async function afterLogin(result) {
  session.set(result.access_token, result.user);
  await refreshLands();
  onAuthChanged();
  toast(`Welcome, ${result.user.name}`, 'success');
  go(result.user.role === 'admin' ? 'admin' : 'home');
}

export function init() {
  $$('[data-auth-tab]').forEach((b) => b.addEventListener('click', () => setTab(b.dataset.authTab)));
  if (prefs.rememberedUser) {
    $('#login-username').value = prefs.rememberedUser;
    $('#remember-me').checked = true;
  }

  $('#login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    showFormError('#login-error', null);
    try {
      const data = readForm(form);
      const result = await busy(form.querySelector('[type=submit]'), () =>
        api.post('/auth/login', { username: data.username, password: data.password }), 'Logging in...');
      prefs.rememberedUser = data.remember ? data.username : null;
      form.reset();
      if (data.remember) $('#login-username').value = data.username;
      await afterLogin(result);
    } catch (err) {
      showFormError('#login-error', err);
    }
  });

  $('#register-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    showFormError('#register-error', null);
    try {
      const d = readForm(form);
      if (!/^[a-z0-9_]{4,30}$/.test(d.username.toLowerCase())) throw new FormError('Username must be 4-30 characters: lowercase letters, numbers or _.');
      if (!/^[6-9]\d{9}$/.test(d.phone)) throw new FormError('Enter a valid 10-digit mobile number.');
      if (d.password.length < 8 || !/[A-Za-z]/.test(d.password) || !/\d/.test(d.password)) throw new FormError('Password must be at least 8 characters with a letter and a number.');
      if (d.password !== d.confirm) throw new FormError('The two passwords do not match.');
      const result = await busy(form.querySelector('[type=submit]'), () => api.post('/auth/register', {
        name: d.name, username: d.username.toLowerCase(), password: d.password, phone: d.phone,
        state: d.state, district: d.district, language: d.language, account_type: d.account_type,
      }), 'Creating account...');
      form.reset();
      prefs.lang = result.user.language || prefs.lang;
      await afterLogin(result);
    } catch (err) {
      showFormError('#register-error', err);
    }
  });

  $('#logout-btn').addEventListener('click', () => {
    session.clear();
    onAuthChanged();
    toast('You have logged out.');
    go('account');
  });

  $('#toggle-land-form').addEventListener('click', () => openLandForm());
  $('#land-cancel').addEventListener('click', closeLandForm);
  $('#land-form').addEventListener('submit', saveLand);
  $('#lands-container').addEventListener('click', onLandAction);
  $('#verify-read-btn').addEventListener('click', readCard);
  $('#verification-form').addEventListener('submit', submitCard);

  on('auth:changed', show);
  on('lands:changed', renderProfile);
}

function openLandForm(land = null) {
  const form = $('#land-form');
  form.reset();
  showFormError('#land-error', null);
  $('#land-edit-id').value = land?.land_id || '';
  if (land) {
    $('#land-name').value = land.name || '';
    $('#land-location').value = land.location || '';
    $('#land-area').value = land.area;
    $('#land-soil').value = land.soil_type;
    $('#land-irrigation').value = land.irrigation_type;
    $('#land-plot').value = land.plot_type || 'field';
  } else {
    $('#land-plot').value = session.isHomeGrower ? 'garden' : 'field';
  }
  form.classList.remove('hidden');
  $('#toggle-land-form').setAttribute('aria-expanded', 'true');
  $('#land-name').focus();
}

function closeLandForm() {
  $('#land-form').classList.add('hidden');
  $('#toggle-land-form').setAttribute('aria-expanded', 'false');
}

async function saveLand(e) {
  e.preventDefault();
  const form = e.currentTarget;
  showFormError('#land-error', null);
  try {
    const d = readForm(form, { numbers: ['area'] });
    if (d.area <= 0) throw new FormError('Area must be more than 0 acres.');
    const body = { name: d.name || null, location: d.location || null, area: d.area, soil_type: d.soil_type, irrigation_type: d.irrigation_type, plot_type: d.plot_type };
    await busy(form.querySelector('[type=submit]'), () =>
      d.land_id ? api.put(`/farmer/land/${encodeURIComponent(d.land_id)}`, body) : api.post('/farmer/land/register', body), 'Saving...');
    closeLandForm();
    await refreshLands();
    toast(d.land_id ? 'Land updated.' : 'Land added.', 'success');
  } catch (err) {
    showFormError('#land-error', err);
  }
}

async function onLandAction(e) {
  const btn = e.target.closest('button[data-land-action]');
  if (!btn) return;
  const land = session.lands.find((l) => l.land_id === btn.dataset.id);
  if (!land) return;
  if (btn.dataset.landAction === 'edit') return openLandForm(land);
  if (btn.dataset.landAction === 'delete') {
    if (!confirm(`Delete "${land.name}"? Its crop cycle history will no longer be shown.`)) return;
    try {
      await api.del(`/farmer/land/${encodeURIComponent(land.land_id)}`);
      await refreshLands();
      toast('Land deleted.', 'success');
    } catch (err) {
      toast(err.message, 'error');
    }
  }
}

function renderProfile() {
  const u = session.user;
  if (!u) return;
  $('#farmer-name').textContent = u.name;
  $('#farmer-username').textContent = u.username;
  $('#farmer-phone').textContent = u.phone;
  $('#farmer-location').textContent = [u.district, u.state].filter(Boolean).join(', ') || '-';
  $('#farmer-language').textContent = LANGUAGE_NAMES[u.language] || u.language || '-';
  $('#farmer-id').textContent = u.farmer_id;
  $('#farmer-account-type').textContent = u.role === 'admin' ? 'Officer' : (ACCOUNT_TYPE_NAMES[u.account_type] || '-');
  render('#farmer-verification', u.role === 'admin' || u.account_type !== 'farmer' ? '<span class="muted">Not needed for this account</span>'
    : levelBadge(u.verification_status === 'verified' ? 'ok' : u.verification_status === 'rejected' ? 'danger' : 'pending', STATUS_TEXT[u.verification_status] || u.verification_status));
  $('#farmer-role').classList.toggle('hidden', u.role !== 'admin');

  const lands = session.lands;
  $('#stat-lands').textContent = lands.length;
  $('#stat-area').textContent = lands.reduce((s, l) => s + (l.area || 0), 0).toFixed(1);
  $('#stat-crops').textContent = lands.reduce((s, l) => s + (l.crop_history?.length || 0), 0);

  if (!lands.length) {
    render('#lands-container', `<div class="card empty">${icon('map-pin')}<p>No lands yet. Add your first land to save scans, soil reports and crop cycles.</p></div>`);
    return;
  }
  render('#lands-container', lands.map((l) => `
    <article class="card">
      <div class="row"><h3 class="spacer card-title">${icon('map-pin')}${esc(l.name || 'Land')}</h3>
        <button class="btn btn-ghost btn-sm" type="button" data-land-action="edit" data-id="${esc(l.land_id)}" aria-label="Edit ${esc(l.name)}">${icon('pencil')}Edit</button>
        <button class="btn btn-danger btn-sm" type="button" data-land-action="delete" data-id="${esc(l.land_id)}" aria-label="Delete ${esc(l.name)}">${icon('trash-2')}Delete</button></div>
      <dl class="kv">
        <dt>Type</dt><dd>${esc(PLOT_NAMES[l.plot_type] || 'Field')}</dd>
        <dt>Area</dt><dd>${esc(l.area)} acres</dd>
        <dt>Soil</dt><dd>${esc(cap(l.soil_type))}</dd>
        <dt>Irrigation</dt><dd>${esc(cap(l.irrigation_type))}</dd>
        <dt>Location</dt><dd>${esc(l.location || 'Not set')}</dd>
        <dt>Land ID</dt><dd>${esc(l.land_id)}</dd>
        <dt>Seasons</dt><dd>${l.crop_history?.length || 0}</dd>
      </dl>
    </article>`).join(''));
}

export async function show() {
  const loggedIn = session.loggedIn;
  $('#auth-section').classList.toggle('hidden', loggedIn);
  $('#profile-dashboard').classList.toggle('hidden', !loggedIn);
  const wanted = new URLSearchParams(location.hash.split('?')[1] || '').get('register');
  if (!loggedIn && wanted) preselectRegister(wanted);
  if (!loggedIn) return;
  renderProfile();
  // The officer may have reviewed the card since the last load: refresh the account from the server.
  try {
    const before = session.user.verification_status;
    session.setUser(await api.get('/auth/me'));
    if (session.user.verification_status !== before) onAuthChanged();
    renderProfile();
  } catch { /* api.js handles an expired session */ }
  loadVerification();
}

// ---------------------------------------------------------------- farmer verification

async function loadVerification() {
  const section = $('#verification-section');
  section.classList.toggle('hidden', !session.isFarmerAccount);
  if (!session.isFarmerAccount) return;
  try {
    const v = await api.get('/verification/me');
    const req = v.latest_request;
    let html = '';
    if (v.verification_status === 'verified') {
      html = notice('success', 'Verified', `<p>Your soil health card was reviewed${req?.reviewed_at ? ` on ${esc(fmtDate(req.reviewed_at))}` : ''}. All farmer features are open.</p>`);
    } else if (v.verification_status === 'pending') {
      html = notice('info', 'Waiting for review', `<p>Sent ${req ? `on ${esc(fmtDate(req.submitted_at))}` : ''}. An agriculture officer of your district (${esc(session.user.district || '-')}) will review it.</p>`);
    } else if (v.verification_status === 'rejected') {
      html = notice('error', 'Not approved', `<p>Officer's note: ${esc(req?.officer_note || '-')}</p><p>You can send your card again below.</p>`);
    } else {
      html = notice('info', 'Not verified yet', '<p>Upload your soil health card. Check the values that were read, then send it for review.</p>');
    }
    render('#verification-status', html);
    $('#verification-form').classList.toggle('hidden', !v.can_submit);
  } catch (err) {
    render('#verification-status', notice('error', 'Could not load verification status', `<p>${esc(err.message)}</p>`));
  }
}

async function readCard() {
  showFormError('#verify-error', null);
  const file = $('#verify-file').files[0];
  if (!file) return showFormError('#verify-error', 'Choose a PDF or photo of your soil health card first.');
  const form = new FormData();
  form.append('file', file);
  try {
    const r = await busy($('#verify-read-btn'), () => api.upload('/soil/extract', form), 'Reading card...');
    verifyUpload = { file_path: r.file_path, method: r.method };
    const n = Object.keys(r.values).length;
    render('#verify-values', `<p>${n} value${n === 1 ? '' : 's'} found. Check them against your card and correct any mistakes.</p>
      <div class="form-grid cols-3">${PARAMS.map(([k, label, unit, step]) => `<div class="field"><label for="verify-${k}">${esc(label)}${unit ? ` (${esc(unit)})` : ''}</label>
        <input id="verify-${k}" name="${k}" type="number" inputmode="decimal" step="${step}" min="0" value="${r.values[k] ? esc(r.values[k].value) : ''}"></div>`).join('')}</div>`);
    $('#verify-submit-btn').classList.remove('hidden');
  } catch (err) {
    showFormError('#verify-error', err);
  }
}

async function submitCard(e) {
  e.preventDefault();
  showFormError('#verify-error', null);
  if (!verifyUpload) return showFormError('#verify-error', 'Read your card first.');
  const values = {};
  for (const [k] of PARAMS) {
    const raw = $(`#verify-${k}`)?.value.trim();
    if (raw) values[k] = Number(raw);
  }
  if (!Object.keys(values).length) return showFormError('#verify-error', 'Enter at least one value from your card.');
  try {
    await busy($('#verify-submit-btn'), () => api.post('/verification/submit', {
      file_path: verifyUpload.file_path, values, source: verifyUpload.method,
    }), 'Sending...');
    verifyUpload = null;
    $('#verification-form').reset();
    render('#verify-values', '');
    $('#verify-submit-btn').classList.add('hidden');
    session.setUser(await api.get('/auth/me'));
    onAuthChanged();
    toast('Sent for review by your district officer.', 'success');
    renderProfile();
    loadVerification();
  } catch (err) {
    showFormError('#verify-error', err);
  }
}
