import { api } from '../api.js';
import { session } from '../state.js';
import { $, $$, esc, icon, render, errorBox, busy, levelBadge, fmtDate, showFormError, toast } from '../ui.js';

let catalog = [];

export function init() {
  $('#order-form').addEventListener('submit', order);
  $('#orders-list').addEventListener('click', cancel);
}

export async function show() {
  if (!catalog.length) {
    try {
      catalog = (await api.get('/inputs/catalog')).products;
    } catch (err) {
      render('#catalog-list', errorBox(err));
      return;
    }
  }
  const groups = [...new Set(catalog.map((p) => p.category))];
  render('#catalog-list', `<h2 class="card-title">${icon('package')}Catalogue (sample)</h2>${groups.map((g) => `<h3 style="margin-top:1rem;">${esc(g)}</h3>
    <div class="table-wrap"><table><thead><tr><th>Item</th><th>Unit</th>${session.loggedIn ? '<th class="num">Quantity</th>' : ''}</tr></thead><tbody>
    ${catalog.filter((p) => p.category === g).map((p) => `<tr><td><label for="qty-${esc(p.product_id)}">${esc(p.name)}</label></td><td>${esc(p.unit)}</td>
      ${session.loggedIn ? `<td class="num"><input id="qty-${esc(p.product_id)}" data-product="${esc(p.product_id)}" type="number" inputmode="decimal" min="0" step="any" style="max-width:110px;"></td>` : ''}</tr>`).join('')}
    </tbody></table></div>`).join('')}`);
  if (session.loggedIn) loadOrders();
}

async function order(e) {
  e.preventDefault();
  showFormError('#order-error', null);
  const items = $$('[data-product]').map((i) => ({ product_id: i.dataset.product, quantity: Number(i.value) })).filter((i) => i.quantity > 0);
  if (!items.length) return showFormError('#order-error', 'Enter a quantity for at least one item.');
  try {
    await busy(e.currentTarget.querySelector('[type=submit]'), () => api.post('/inputs/orders', { items, note: $('#order-note').value.trim() || null }), 'Sending...');
    $$('[data-product]').forEach((i) => { i.value = ''; });
    $('#order-note').value = '';
    toast('Order request sent. No payment has been taken.', 'success');
    loadOrders();
  } catch (err) {
    showFormError('#order-error', err);
  }
}

async function loadOrders() {
  try {
    const { orders } = await api.get('/inputs/orders');
    render('#orders-list', orders.length ? orders.map((o) => `<div class="card"><div class="row"><strong class="spacer">Request ${esc(o.order_id)} - ${esc(fmtDate(o.created_at))}</strong>${levelBadge(o.status)}</div>
      <ul>${o.items.map((i) => `<li>${esc(i.name)}: ${esc(i.quantity)} ${esc(i.unit)}</li>`).join('')}</ul>${o.note ? `<p class="muted">${esc(o.note)}</p>` : ''}
      <p class="muted text-sm">Payment: ${esc(o.payment)}</p>
      ${o.status === 'requested' ? `<button class="btn btn-ghost btn-sm" type="button" data-cancel="${esc(o.order_id)}">Cancel request</button>` : ''}</div>`).join('')
      : `<div class="card empty">${icon('package')}<p>No order requests yet.</p></div>`);
  } catch (err) {
    render('#orders-list', errorBox(err));
  }
}

async function cancel(e) {
  const b = e.target.closest('[data-cancel]');
  if (!b) return;
  try {
    await api.post(`/inputs/orders/${encodeURIComponent(b.dataset.cancel)}/cancel`);
    loadOrders();
  } catch (err) {
    toast(err.message, 'error');
  }
}
