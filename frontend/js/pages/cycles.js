import { api } from '../api.js';
import { session, on } from '../state.js';
import { $, esc, icon, render, errorBox, busy, levelBadge, meter, cap, fmtDate, today, readForm, showFormError, toast, options } from '../ui.js';
import { ref, refreshLands } from '../app.js';

export function init() {
  $('#cycle-sowing-date').max = today();
  $('#cycle-sowing-date').value = today();
  $('#cycle-form').addEventListener('submit', start);
  $('#cycles-container').addEventListener('click', onAction);
  $('#cycles-container').addEventListener('submit', onActivity);
  on('ref:loaded', fillCrops);
}

export function show() {
  fillCrops();
  if (session.loggedIn) load();
}

function fillCrops() {
  const sel = $('#cycle-crop');
  if (sel.dataset.filled || !ref.crops.length) return;
  sel.innerHTML = options(ref.crops, { empty: 'Select crop' });
  sel.dataset.filled = '1';
}

async function start(e) {
  e.preventDefault();
  showFormError('#cycle-error', null);
  try {
    const d = readForm(e.currentTarget);
    if (!d.land_id) throw new Error('Add a land in your Account first.');
    await busy(e.currentTarget.querySelector('[type=submit]'), () => api.post('/cropcycle/start', d), 'Starting...');
    toast('Crop cycle started.', 'success');
    await refreshLands();
    load();
  } catch (err) {
    showFormError('#cycle-error', err);
  }
}

async function load() {
  render('#cycles-container', '<p class="muted">Loading crop cycles...</p>');
  try {
    const { cycles } = await api.get('/cropcycle/mine');
    if (!cycles.length) {
      render('#cycles-container', `<div class="card empty">${icon('sprout')}<p>No crop cycles yet. Start one above.</p></div>`);
      return;
    }
    const landName = (id) => session.lands.find((l) => l.land_id === id)?.name || id;
    render('#cycles-container', `<h2 data-i18n="activeCropCycles">Your crop cycles</h2><div class="grid grid-2">${cycles.map((c) => {
      const pct = c.typical_duration_days ? Math.min(100, (100 * c.days_since_sowing) / c.typical_duration_days) : 0;
      return `<article class="card">
        <div class="row"><h3 class="spacer card-title">${icon('sprout')}${esc(cap(c.crop))}</h3>${levelBadge(c.status === 'active' ? 'ok' : 'medium', cap(c.status))}</div>
        <dl class="kv"><dt>Land</dt><dd>${esc(landName(c.land_id))}</dd><dt>Season</dt><dd>${esc(cap(c.season))}</dd><dt>Sown</dt><dd>${esc(fmtDate(c.sowing_date))}</dd>
          <dt>Stage</dt><dd>${esc(cap(c.growth_stage))} (estimated)</dd></dl>
        ${c.typical_duration_days ? `<p style="margin:0.75rem 0 0.25rem;">Day ${c.days_since_sowing} of about ${c.typical_duration_days}</p>${meter(pct)}` : ''}
        <p class="muted text-sm" style="margin-top:0.5rem;">${esc(c.growth_stage_basis)}</p>
        ${c.activities.length ? `<details><summary>${c.activities.length} logged activit${c.activities.length === 1 ? 'y' : 'ies'}</summary><ul>${c.activities.slice().reverse().map((a) =>
          `<li><strong>${esc(cap(a.type))}</strong> - ${esc(fmtDate(a.at))}${a.description ? `: ${esc(a.description)}` : ''}</li>`).join('')}</ul></details>` : ''}
        ${c.status === 'active' ? `<form class="form-grid" data-cycle="${esc(c.cycle_id)}" style="margin-top:0.75rem;" novalidate>
          <div class="field"><label for="act-type-${esc(c.cycle_id)}">Log activity</label><select id="act-type-${esc(c.cycle_id)}" name="activity_type">
            ${options([['irrigation', 'Irrigation'], ['fertilizer', 'Fertilizer'], ['pesticide', 'Plant protection spray'], ['weeding', 'Weeding'], ['harvest', 'Harvest'], ['other', 'Other']])}</select></div>
          <div class="field"><label for="act-desc-${esc(c.cycle_id)}">Note</label><input id="act-desc-${esc(c.cycle_id)}" name="description" maxlength="500"></div>
          <div class="full row"><button class="btn btn-secondary btn-sm" type="submit">${icon('plus')}Log</button>
            <a class="btn btn-ghost btn-sm" href="#/disease">${icon('scan-search')}Check plant health</a>
            <button class="btn btn-ghost btn-sm" type="button" data-complete="${esc(c.cycle_id)}">${icon('check')}Mark harvested</button></div>
        </form>` : ''}
      </article>`;
    }).join('')}</div>`);
  } catch (err) {
    render('#cycles-container', errorBox(err, 'Could not load crop cycles'));
  }
}

async function onActivity(e) {
  const form = e.target.closest('form[data-cycle]');
  if (!form) return;
  e.preventDefault();
  try {
    await api.post(`/cropcycle/${encodeURIComponent(form.dataset.cycle)}/activity`, {
      activity_type: form.activity_type.value, description: form.description.value.trim(),
    });
    toast('Activity logged.', 'success');
    load();
  } catch (err) {
    toast(err.message, 'error');
  }
}

async function onAction(e) {
  const b = e.target.closest('[data-complete]');
  if (!b) return;
  if (!confirm('Mark this crop cycle as harvested/completed?')) return;
  try {
    await api.post(`/cropcycle/${encodeURIComponent(b.dataset.complete)}/complete`);
    load();
  } catch (err) {
    toast(err.message, 'error');
  }
}
