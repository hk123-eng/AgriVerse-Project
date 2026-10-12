import { api } from '../api.js';
import { session } from '../state.js';
import { $, esc, icon, render, errorBox, busy, levelBadge, fmtDate, cap, readForm, showFormError, toast, FormError } from '../ui.js';

export const CATEGORY_LABELS = { water: 'Water / irrigation', seeds: 'Seed quality', fertilizer: 'Fertilizer', pests: 'Pest / disease',
  market: 'Market price', subsidy: 'Subsidy / scheme', land: 'Land dispute', equipment: 'Equipment', other: 'Other' };

export function init() {
  $('#complaint-form').addEventListener('submit', submit);
}

export function show() {
  if (session.loggedIn) load();
}

async function submit(e) {
  e.preventDefault();
  const form = e.currentTarget;
  showFormError('#complaint-error', null);
  try {
    const d = readForm(form);
    if (d.description.length < 10) throw new FormError('Please describe the problem in at least 10 characters.');
    const r = await busy(form.querySelector('[type=submit]'), () => api.post('/complaints/', d), 'Submitting...');
    form.reset();
    toast(`Complaint submitted. Reference ${r.complaint.id}.`, 'success');
    load();
  } catch (err) {
    showFormError('#complaint-error', err);
  }
}

export function complaintCard(c, { admin = false } = {}) {
  return `<article class="card">
    <div class="row"><h3 class="spacer">${esc(c.subject)}</h3>${levelBadge(c.status, cap(c.status))}</div>
    ${admin ? `<p><strong>${esc(c.farmerName)}</strong> - ${esc(c.farmerPhone)}, ${esc(c.farmerDistrict)}</p>` : ''}
    <p class="muted text-sm">${esc(CATEGORY_LABELS[c.category] || c.category)} - ${esc(fmtDate(c.createdAt))} - urgency ${levelBadge(c.urgency === 'high' ? 'high' : c.urgency === 'medium' ? 'medium' : 'neutral', cap(c.urgency))} - ref ${esc(c.id)}</p>
    <p>${esc(c.description)}</p>
    ${c.adminResponse ? `<div class="notice notice-success">${icon('message-circle')}<div><p class="notice-label">Response${c.resolvedBy ? ` from ${esc(c.resolvedBy)}` : ''}</p><p>${esc(c.adminResponse)}</p></div></div>` : ''}
    ${admin && c.status !== 'resolved' ? `<div class="row">${c.status === 'pending' ? `<button class="btn btn-secondary btn-sm" type="button" data-progress="${esc(c.id)}">${icon('clock')}Mark in progress</button>` : ''}
      <button class="btn btn-primary btn-sm" type="button" data-resolve="${esc(c.id)}">${icon('check')}Resolve</button></div>` : ''}
  </article>`;
}

async function load() {
  try {
    const list = await api.get('/complaints/my');
    render('#my-complaints-container', list.length ? list.map((c) => complaintCard(c)).join('') : `<div class="card empty">${icon('inbox')}<p>No complaints submitted yet.</p></div>`);
  } catch (err) {
    render('#my-complaints-container', errorBox(err, 'Could not load your complaints'));
  }
}
