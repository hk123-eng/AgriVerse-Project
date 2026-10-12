import { api } from '../api.js';
import { session } from '../state.js';
import { $, $$, esc, icon, render, errorBox, busy, levelBadge, fmtRs, fmtDate, cap, today, readForm, showFormError, toast, openDialog, closeDialog } from '../ui.js';

let bookingFor = null;

export function init() {
  $$('[data-eq-tab]').forEach((b) => b.addEventListener('click', () => setTab(b.dataset.eqTab)));
  $('#equipment-form').addEventListener('submit', create);
  $('#equipment-list').addEventListener('click', (e) => {
    const b = e.target.closest('[data-book]');
    if (!b) return;
    bookingFor = b.dataset.book;
    $('#booking-equipment-name').textContent = b.dataset.name;
    $('#booking-form').reset();
    $('#booking-start').min = today();
    $('#booking-end').min = today();
    showFormError('#booking-error', null);
    openDialog($('#booking-modal'));
  });
  $('#booking-form').addEventListener('submit', book);
  $('#bookings-list').addEventListener('click', decide);
}

export function show() {
  if (session.loggedIn) loadList();
}

function setTab(name) {
  $$('[data-eq-tab]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.eqTab === name)));
  ['browse', 'bookings', 'list'].forEach((n) => $(`#eq-${n}`).classList.toggle('hidden', n !== name));
  if (name === 'browse') loadList();
  if (name === 'bookings') loadBookings();
}

async function loadList() {
  render('#equipment-list', '<p class="muted">Loading...</p>');
  try {
    const r = await api.get('/equipment');
    if (!r.equipment.length) {
      render('#equipment-list', `<div class="card empty">${icon('tractor')}<p>No equipment listed in ${esc(r.district || 'your district')} yet. List yours in "List my equipment".</p></div>`);
      return;
    }
    render('#equipment-list', `<p>Equipment in <strong>${esc(r.district || 'all districts')}</strong></p><div class="grid grid-2">${r.equipment.map((e) => `
      <article class="card"><h3 class="card-title">${icon('tractor')}${esc(e.name)}</h3>
        <dl class="kv"><dt>Type</dt><dd>${esc(cap(e.category))}</dd><dt>Rate</dt><dd>${fmtRs(e.rate_per_day)} per day</dd><dt>Owner</dt><dd>${esc(e.is_mine ? 'You' : e.owner_name)}</dd></dl>
        ${e.description ? `<p style="margin-top:0.5rem;">${esc(e.description)}</p>` : ''}
        ${e.is_mine ? levelBadge('neutral', 'Your listing') : `<div class="form-actions"><button class="btn btn-secondary btn-sm" type="button" data-book="${esc(e.equipment_id)}" data-name="${esc(e.name)}">${icon('calendar-plus')}Request booking</button></div>`}
      </article>`).join('')}</div>`);
  } catch (err) {
    render('#equipment-list', errorBox(err));
  }
}

async function loadBookings() {
  render('#bookings-list', '<p class="muted">Loading...</p>');
  try {
    const r = await api.get('/equipment/bookings');
    const row = (b, incoming) => `<li><div class="row"><div class="spacer"><strong>${esc(b.equipment_name)}</strong> - ${esc(fmtDate(b.start_date))} to ${esc(fmtDate(b.end_date))}
        ${incoming ? `<br>Requested by ${esc(b.requester_name)}${b.requester_phone ? `, phone ${esc(b.requester_phone)}` : ''}` : ''}
        ${b.message ? `<br><span class="muted">"${esc(b.message)}"</span>` : ''}</div>${levelBadge(b.status)}</div>
        ${b.status === 'requested' ? `<div class="row" style="margin-top:0.5rem;">${incoming
          ? `<button class="btn btn-primary btn-sm" type="button" data-decide="accepted" data-id="${esc(b.booking_id)}">Accept</button><button class="btn btn-danger btn-sm" type="button" data-decide="declined" data-id="${esc(b.booking_id)}">Decline</button>`
          : `<button class="btn btn-ghost btn-sm" type="button" data-decide="cancelled" data-id="${esc(b.booking_id)}">Cancel request</button>`}</div>` : ''}</li>`;
    render('#bookings-list', `
      <div class="card"><h2>Requests for my equipment</h2>${r.incoming.length ? `<ul class="list-plain">${r.incoming.map((b) => row(b, true)).join('')}</ul>` : '<p class="muted">None yet.</p>'}
        <p class="muted text-sm">The renter's phone number is shown only after you accept.</p></div>
      <div class="card"><h2>My requests</h2>${r.requested.length ? `<ul class="list-plain">${r.requested.map((b) => row(b, false)).join('')}</ul>` : '<p class="muted">None yet.</p>'}</div>`);
  } catch (err) {
    render('#bookings-list', errorBox(err));
  }
}

async function decide(e) {
  const b = e.target.closest('[data-decide]');
  if (!b) return;
  try {
    await api.put(`/equipment/bookings/${encodeURIComponent(b.dataset.id)}`, { status: b.dataset.decide });
    toast(`Booking ${b.dataset.decide}.`, 'success');
    loadBookings();
  } catch (err) {
    toast(err.message, 'error');
  }
}

async function create(e) {
  e.preventDefault();
  const form = e.currentTarget; // currentTarget is null after an await
  showFormError('#equipment-error', null);
  try {
    const d = readForm(form, { numbers: ['rate_per_day'] });
    await busy(form.querySelector('[type=submit]'), () => api.post('/equipment', d), 'Saving...');
    form.reset();
    toast('Equipment listed.', 'success');
    setTab('browse');
  } catch (err) {
    showFormError('#equipment-error', err);
  }
}

async function book(e) {
  e.preventDefault();
  showFormError('#booking-error', null);
  try {
    const d = readForm(e.currentTarget);
    if (d.end_date < d.start_date) throw new Error('The end date must be on or after the start date.');
    await busy(e.currentTarget.querySelector('[type=submit]'), () => api.post(`/equipment/${encodeURIComponent(bookingFor)}/book`, d), 'Sending...');
    closeDialog($('#booking-modal'));
    toast('Booking request sent to the owner.', 'success');
  } catch (err) {
    showFormError('#booking-error', err);
  }
}
