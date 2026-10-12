import { api } from '../api.js';
import { session, on } from '../state.js';
import { $, esc, icon, render, errorBox, busy, levelBadge, fmtDate, fmtNum, cap, today, readForm, showFormError, toast, options } from '../ui.js';
import { ref } from '../app.js';

export function init() {
  $('#lot-date').max = today();
  $('#lot-date').value = today();
  $('#storage-form').addEventListener('submit', add);
  $('#storage-list').addEventListener('click', onAction);
  on('ref:loaded', fill);
}

export function show() {
  fill();
  if (session.loggedIn) load();
}

function fill() {
  const sel = $('#lot-crop');
  if (sel.dataset.filled || !ref.crops.length) return;
  sel.innerHTML = options(ref.crops, { empty: 'Select crop' });
  sel.dataset.filled = '1';
}

async function add(e) {
  e.preventDefault();
  const form = e.currentTarget; // currentTarget is null after an await
  showFormError('#storage-error', null);
  try {
    const d = readForm(form, { numbers: ['quantity_kg'] });
    await busy(form.querySelector('[type=submit]'), () => api.post('/storage/lots', { ...d, note: d.note || null }), 'Saving...');
    toast('Lot added.', 'success');
    form.reset();
    $('#lot-date').value = today();
    load();
  } catch (err) {
    showFormError('#storage-error', err);
  }
}

async function load() {
  try {
    const r = await api.get('/storage/lots');
    if (!r.lots.length) {
      render('#storage-list', `<div class="card empty">${icon('warehouse')}<p>No stored lots yet.</p></div>`);
      return;
    }
    render('#storage-list', `<p><strong>${fmtNum(r.total_kg)} kg</strong> in storage${r.alert_count ? ` - ${levelBadge('warning', `${r.alert_count} need attention`)}` : ''}</p>
      <div class="grid grid-2">${r.lots.map((l) => `<article class="card ${l.alerts.some((a) => a.level === 'severe') ? 'danger' : ''}">
        <div class="row"><h3 class="spacer card-title">${icon('package')}${esc(cap(l.crop))}</h3>
          <button class="btn btn-danger btn-sm" type="button" data-delete="${esc(l.lot_id)}" aria-label="Remove ${esc(l.crop)} lot">${icon('trash-2')}Remove</button></div>
        <dl class="kv"><dt>Quantity</dt><dd>${fmtNum(l.quantity_kg)} kg</dd><dt>Where</dt><dd>${esc(l.location)} (${esc(cap(l.storage_type))})</dd>
          <dt>Stored</dt><dd>${esc(fmtDate(l.stored_on))}</dd>
          <dt>Use by (approx.)</dt><dd>${l.expected_until ? `${esc(fmtDate(l.expected_until))} (${l.days_left >= 0 ? `${l.days_left} days left` : `${-l.days_left} days ago`})` : 'Unknown'}</dd></dl>
        ${l.alerts.map((a) => `<p style="margin-top:0.5rem;">${levelBadge(a.level === 'severe' ? 'severe' : a.level === 'warning' ? 'warning' : 'neutral', a.level === 'info' ? 'Note' : cap(a.level))} ${esc(a.text)}</p>`).join('')}
        <form class="row" data-lot="${esc(l.lot_id)}" style="margin-top:0.75rem;" novalidate>
          <div class="field"><label for="qty-${esc(l.lot_id)}">Update quantity (kg)</label><input id="qty-${esc(l.lot_id)}" name="quantity_kg" type="number" min="0" value="${esc(l.quantity_kg)}" style="max-width:160px;"></div>
          <button class="btn btn-secondary btn-sm" type="submit" style="align-self:flex-end;">Update</button></form>
        ${l.note ? `<p class="muted">${esc(l.note)}</p>` : ''}
      </article>`).join('')}</div>
      <p class="basis">${esc(r.lots[0].shelf_life_basis)}</p>`);
    $('#storage-list').querySelectorAll('form[data-lot]').forEach((f) => f.addEventListener('submit', update));
  } catch (err) {
    render('#storage-list', errorBox(err));
  }
}

async function update(e) {
  e.preventDefault();
  const f = e.currentTarget;
  const q = Number(f.quantity_kg.value);
  if (!Number.isFinite(q) || q < 0) return toast('Enter a valid quantity.', 'error');
  try {
    await api.put(`/storage/lots/${encodeURIComponent(f.dataset.lot)}`, { quantity_kg: q });
    toast('Quantity updated.', 'success');
    load();
  } catch (err) {
    toast(err.message, 'error');
  }
}

async function onAction(e) {
  const b = e.target.closest('[data-delete]');
  if (!b || !confirm('Remove this storage lot?')) return;
  try {
    await api.del(`/storage/lots/${encodeURIComponent(b.dataset.delete)}`);
    load();
  } catch (err) {
    toast(err.message, 'error');
  }
}
