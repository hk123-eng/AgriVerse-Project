// District officer dashboard. Access is decided by the server (role=admin on the account,
// district-scoped endpoints) - nothing here grants access on its own.
import { api } from '../api.js';
import { session } from '../state.js';
import { $, $$, esc, icon, render, errorBox, fmtNum, fmtDate, cap, showFormError, toast, openDialog, closeDialog, busy } from '../ui.js';
import { complaintCard } from './complaints.js';
import { PARAMS } from './soil.js';

let filter = 'all';
let resolving = null;

export function init() {
  $('#admin-filters').addEventListener('click', (e) => {
    const b = e.target.closest('[data-admin-filter]');
    if (!b) return;
    filter = b.dataset.adminFilter;
    $$('[data-admin-filter]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    loadComplaints();
  });
  $('#admin-complaints-container').addEventListener('click', async (e) => {
    const p = e.target.closest('[data-progress]');
    const r = e.target.closest('[data-resolve]');
    if (p) {
      try {
        await api.put(`/complaints/admin/${encodeURIComponent(p.dataset.progress)}`, { status: 'in-progress' });
        loadAll();
      } catch (err) { toast(err.message, 'error'); }
    }
    if (r) {
      resolving = r.dataset.resolve;
      $('#resolve-form').reset();
      showFormError('#resolve-error', null);
      openDialog($('#resolve-modal'));
    }
  });
  $('#admin-verification-container').addEventListener('click', onVerificationAction);
  $('#resolve-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const text = $('#resolve-response').value.trim();
    if (!text) return showFormError('#resolve-error', 'Write a response for the farmer.');
    try {
      await busy(e.currentTarget.querySelector('[type=submit]'), () =>
        api.put(`/complaints/admin/${encodeURIComponent(resolving)}`, { status: 'resolved', admin_response: text }), 'Saving...');
      closeDialog($('#resolve-modal'));
      toast('Complaint resolved.', 'success');
      loadAll();
    } catch (err) {
      showFormError('#resolve-error', err);
    }
  });
}

export function show() {
  const isAdmin = session.isAdmin;
  $('#admin-auth-section').classList.toggle('hidden', isAdmin);
  $('#admin-dashboard').classList.toggle('hidden', !isAdmin);
  if (isAdmin) loadAll();
}

function district() { return session.user.district; }

async function loadAll() {
  $('#admin-district-name').textContent = district();
  $('#admin-officer-id').textContent = `${session.user.name} (${session.user.username})`;
  try {
    const s = await api.get(`/complaints/admin/stats/${encodeURIComponent(district())}`);
    $('#admin-total-farmers').textContent = s.totalFarmers;
    $('#admin-total-area').textContent = fmtNum(s.totalArea, 1);
    $('#admin-pending-complaints').textContent = s.pending;
    $('#admin-resolved-complaints').textContent = s.resolved;
  } catch (err) {
    toast(err.message, 'error');
  }
  loadVerifications();
  loadComplaints();
  loadFarmers();
}

// ---------------------------------------------------------------- farmer verification (own district only)

const LABELS = Object.fromEntries(PARAMS.map(([k, label, unit]) => [k, unit ? `${label} (${unit})` : label]));
const cardUrls = [];

async function loadVerifications() {
  cardUrls.splice(0).forEach((u) => URL.revokeObjectURL(u));
  try {
    const { requests } = await api.get('/verification/admin/requests', { status: 'pending' });
    render('#admin-verification-container', requests.length ? requests.map((r) => `
      <article class="card" data-request="${esc(r.request_id)}">
        <h3 class="card-title">${icon('badge-check')}${esc(r.farmer?.name || 'Farmer')}</h3>
        <p class="muted">${esc(r.farmer?.phone || '')} - ${esc(r.farmer?.district || '')}${r.farmer?.state ? `, ${esc(r.farmer.state)}` : ''} - sent ${esc(fmtDate(r.submitted_at))}</p>
        <dl class="kv">${Object.entries(r.values).map(([k, v]) => `<dt>${esc(LABELS[k] || cap(k))}</dt><dd>${esc(v)}</dd>`).join('') || '<dt>Values</dt><dd>none</dd>'}</dl>
        <div class="form-actions"><button class="btn btn-secondary btn-sm" type="button" data-view-card="${esc(r.request_id)}">${icon('file-text')}View card</button></div>
        <div class="field" style="margin-top:0.75rem;"><label for="note-${esc(r.request_id)}">Note to the farmer (required to reject)</label>
          <textarea id="note-${esc(r.request_id)}" data-note maxlength="1000"></textarea></div>
        <p class="field-error" role="alert" data-error></p>
        <div class="form-actions">
          <button class="btn btn-primary btn-sm" type="button" data-decide="approve" data-id="${esc(r.request_id)}">${icon('check')}Approve</button>
          <button class="btn btn-danger btn-sm" type="button" data-decide="reject" data-id="${esc(r.request_id)}">${icon('x')}Reject</button>
        </div>
      </article>`).join('') : `<div class="card empty">${icon('inbox')}<p>No verification requests waiting.</p></div>`);
  } catch (err) {
    render('#admin-verification-container', errorBox(err));
  }
}

async function onVerificationAction(e) {
  const view = e.target.closest('[data-view-card]');
  const decide = e.target.closest('[data-decide]');
  if (view) {
    try {
      const url = await api.imageUrl(`/verification/admin/${encodeURIComponent(view.dataset.viewCard)}/file`);
      cardUrls.push(url);
      window.open(url, '_blank', 'noopener');
    } catch (err) { toast(err.message, 'error'); }
  }
  if (decide) {
    const card = decide.closest('[data-request]');
    const note = card.querySelector('[data-note]').value.trim();
    const errEl = card.querySelector('[data-error]');
    errEl.textContent = '';
    if (decide.dataset.decide === 'reject' && !note) {
      errEl.textContent = 'Write a note telling the farmer why the card was not accepted.';
      return;
    }
    try {
      await busy(decide, () => api.put(`/verification/admin/${encodeURIComponent(decide.dataset.id)}`, { decision: decide.dataset.decide, note: note || null }), 'Saving...');
      toast(decide.dataset.decide === 'approve' ? 'Farmer verified.' : 'Request rejected. The farmer will see your note.', 'success');
      loadVerifications();
      loadFarmers();
    } catch (err) {
      errEl.textContent = err.message;
    }
  }
}

async function loadComplaints() {
  try {
    const list = await api.get(`/complaints/admin/district/${encodeURIComponent(district())}`, { status: filter });
    render('#admin-complaints-container', list.length ? list.map((c) => complaintCard(c, { admin: true })).join('') : `<div class="card empty">${icon('inbox')}<p>No complaints.</p></div>`);
  } catch (err) {
    render('#admin-complaints-container', errorBox(err));
  }
}

async function loadFarmers() {
  try {
    const farmers = await api.get('/farmer/all');
    render('#admin-farmers-container', farmers.length ? `<div class="table-wrap"><table><thead><tr><th>Name</th><th>Phone</th><th>Account</th><th class="num">Lands</th><th class="num">Acres</th></tr></thead><tbody>
      ${farmers.map((f) => `<tr><td>${esc(f.name)}</td><td>${esc(f.phone)}</td><td>${esc(f.account_type === 'home_grower' ? 'Home grower' : `Farmer - ${cap(f.verification_status)}`)}</td><td class="num">${f.lands.length}</td><td class="num">${fmtNum(f.lands.reduce((s, l) => s + l.area, 0), 1)}</td></tr>`).join('')}
      </tbody></table></div>` : `<div class="card empty">${icon('users')}<p>No farmers registered in this district yet.</p></div>`);
  } catch (err) {
    render('#admin-farmers-container', errorBox(err));
  }
}
