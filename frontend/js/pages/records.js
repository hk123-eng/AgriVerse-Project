// My records (under More): what used to be the home dashboard - the farm summary for an account, or the
// recent results kept on this device for a guest.
import { api } from '../api.js';
import { session, on, deviceHistory } from '../state.js';
import { $, esc, icon, render, cap, fmtDate, levelBadge, errorBox, notice } from '../ui.js';

export function init() {
  $('#home-land').addEventListener('change', (e) => { session.setActiveLand(e.target.value); loadContext(); });
  $('#device-history-clear').addEventListener('click', () => deviceHistory.clear());
  on('history:changed', renderDeviceHistory);
  on('auth:changed', show);
  on('lands:changed', () => { if (location.hash.startsWith('#/records')) loadContext(); });
}

export function show() {
  const loggedIn = session.loggedIn;
  $('#home-guest').classList.toggle('hidden', loggedIn);
  $('#home-dashboard').classList.toggle('hidden', !loggedIn);
  renderDeviceHistory();
  if (loggedIn) {
    $('#home-greeting').textContent = `Hello, ${session.user.name}`;
    renderVerifyBanner();
    loadContext();
  }
}

// Guest results kept in this browser only (see state.js deviceHistory).
function renderDeviceHistory() {
  const items = deviceHistory.list();
  $('#home-device-history').classList.toggle('hidden', session.loggedIn || !items.length);
  render('#device-history-list', items.map((h) => `<li><strong>${esc(h.kind)}:</strong> ${esc(h.title)}${h.detail ? ` <span class="muted">- ${esc(h.detail)}</span>` : ''}
    <span class="muted text-sm">(${esc(fmtDate(h.at))})</span></li>`).join(''));
}

function renderVerifyBanner() {
  const u = session.user;
  let html = '';
  if (session.isFarmerAccount && u.verification_status !== 'verified') {
    const text = {
      pending: 'Your soil health card is waiting for review by your district officer.',
      rejected: 'Your verification was not approved. See the officer\'s note and send your card again.',
    }[u.verification_status] || 'Send your soil health card for review to open crop cycles, schemes, complaints, equipment, inputs and storage.';
    html = notice('info', 'Farmer verification', `<p>${esc(text)}</p><p><a href="#/account">Open verification</a></p>`);
  }
  render('#home-verify-banner', html);
}

async function loadContext() {
  const land = session.activeLand;
  if (!land) {
    render('#home-context', `<div class="card empty">${icon('map-pin')}<p>Add a land in your Account to see its health summary here.</p><a class="btn btn-secondary btn-sm" href="#/account">Add land</a></div>`);
    return;
  }
  render('#home-context', '<p class="muted">Loading farm summary...</p>');
  try {
    const ctx = await api.get(`/farm-context/${encodeURIComponent(land.land_id)}`);
    const scan = ctx.plantHealth.latestScan;
    const soil = ctx.soil;
    const cycles = ctx.crop.activeCycles;
    render('#home-context', `
      <div class="card"><h3 class="card-title">${icon('scan-search')}Latest plant scan</h3>
        ${scan ? `<p>${levelBadge(scan.status)} <strong>${esc(scan.condition)}</strong></p>
          <p class="muted">${fmtDate(scan.timestamp)}${scan.plant_health_score != null ? ` - Plant Health Score ${scan.plant_health_score}/100` : ''}</p>`
          : '<p class="muted">No scans for this land yet.</p>'}
        <a href="#/disease">Open plant health</a></div>
      <div class="card"><h3 class="card-title">${icon('flask-conical')}Soil</h3>
        ${soil.reportId ? `<p>Soil score <strong>${esc(soil.soilScore ?? '-')}/100</strong> (tested ${fmtDate(soil.date)})</p>
          <p>${soil.deficiencies.length ? `Low: ${soil.deficiencies.map((d) => esc(cap(d))).join(', ')}` : 'No deficiencies found in tested values.'}</p>`
          : '<p class="muted">No soil test saved for this land.</p>'}
        <a href="#/soil">Open soil &amp; fertilizer</a></div>
      <div class="card"><h3 class="card-title">${icon('calendar-range')}Crops</h3>
        ${cycles.length ? cycles.map((c) => `<p><strong>${esc(cap(c.crop))}</strong> - day ${c.days_since_sowing}, ${esc(cap(c.growth_stage))} (estimated)</p>`).join('')
          : '<p class="muted">No active crop cycle.</p>'}
        <a href="#/cycles">Open crop cycles</a></div>`);
  } catch (err) {
    render('#home-context', errorBox(err, 'Could not load the farm summary'));
  }
}
