import { api } from '../api.js';
import { on } from '../state.js';
import { $, esc, icon, render, errorBox, busy, levelBadge, fmtNum, fmtRs, cap, basis, readForm, showFormError, options } from '../ui.js';
import { ref } from '../app.js';

const COSTS = ['seed_cost', 'fertilizer_cost', 'pesticide_cost', 'labor_cost', 'irrigation_cost', 'machinery_cost'];

export function init() {
  $('#expense-form').addEventListener('submit', estimate);
  on('ref:loaded', fillCrops);
}

export function show() { fillCrops(); }

function fillCrops() {
  const sel = $('#exp-crop');
  if (sel.dataset.filled || !ref.crops.length) return;
  sel.innerHTML = options(ref.crops, { empty: 'Select crop' });
  sel.dataset.filled = '1';
}

const range = (r, f) => `${f(r.low)} - ${f(r.high)}`;

async function estimate(e) {
  e.preventDefault();
  showFormError('#expense-error', null);
  try {
    const d = readForm(e.currentTarget, { numbers: ['area_acres', ...COSTS] });
    if (d.area_acres <= 0) throw new Error('Area must be more than 0 acres.');
    COSTS.forEach((k) => { if (d[k] === '' || d[k] === undefined) d[k] = 0; });
    const r = await busy($('#expense-btn'), () => api.post('/expense/estimate', { ...d, season: d.season || null }), 'Calculating...');
    const lossRisk = r.risk.startsWith('loss');
    render('#expense-results', `
      <div class="card ${r.risk === 'loss likely' ? 'danger' : ''}"><h2 class="card-title">${icon('calculator')}${esc(cap(r.crop))}, ${esc(r.area_acres)} acres</h2>
        <p>${levelBadge(r.risk === 'loss likely' ? 'danger' : lossRisk ? 'medium' : 'ok', cap(r.risk))}</p>
        <div class="table-wrap"><table><tbody>
          <tr><th>Expected yield</th><td class="num">${range(r.yield_kg, (v) => `${fmtNum(v)} kg`)}</td></tr>
          <tr><th>Price (per quintal)</th><td class="num">${r.price_per_quintal.low === r.price_per_quintal.high ? fmtRs(r.price_per_quintal.low) : range(r.price_per_quintal, fmtRs)}</td></tr>
          <tr><th>Income</th><td class="num">${range(r.revenue, fmtRs)}</td></tr>
          <tr><th>Your total cost</th><td class="num">${fmtRs(r.total_cost)} (${fmtRs(r.cost_per_acre)}/acre)</td></tr>
          <tr><th>Profit</th><td class="num"><strong>${range(r.profit, fmtRs)}</strong></td></tr>
          <tr><th>Break-even price</th><td class="num">${r.break_even_price_per_quintal.low != null ? `${range(r.break_even_price_per_quintal, fmtRs)} per quintal` : '-'}</td></tr>
        </tbody></table></div>
        <p class="muted text-sm" style="margin-top:0.5rem;">Price basis: ${esc(r.price_per_quintal.basis)}. Yield basis: ${esc(r.yield_basis)}.</p>
        ${basis(r.basis)}</div>
      ${r.total_cost ? `<div class="card"><h3>Cost breakdown</h3><div class="table-wrap"><table><thead><tr><th>Item</th><th class="num">Amount</th><th class="num">Share</th></tr></thead><tbody>
        ${r.expense_breakdown.map((x) => `<tr><td>${esc(x.category)}</td><td class="num">${fmtRs(x.amount)}</td><td class="num">${x.percentage}%</td></tr>`).join('')}</tbody></table></div></div>` : ''}`);
  } catch (err) {
    if (err.name === 'FormError' || !err.status) showFormError('#expense-error', err);
    else render('#expense-results', errorBox(err));
  }
}
