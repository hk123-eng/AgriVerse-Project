// Market prices: answer first for the crop asked about last time; ask only when no crop is known yet.
import { api } from '../api.js';
import { on, rememberGuestResult, answers } from '../state.js';
import { $, $$, esc, render, notice, fmtRs, cap, options, resultCard, friendlyErrorBox } from '../ui.js';
import { t } from '../i18n.js';
import { ref, go } from '../app.js';

export function init() {
  $('#market-form').addEventListener('submit', choose);
  on('ref:loaded', fill);
}

function showStep(name) {
  $$('#page-market [data-step]').forEach((el) => el.classList.toggle('hidden', el.dataset.step !== name));
}

export function show(step) {
  fill();
  if (step === 'ask') return showStep('ask');
  if (!answers.get('marketCrop')) return go('market/ask', { replace: true });
  showStep('answer');
  load();
}

function fill() {
  const sel = $('#market-commodity');
  if (!ref.crops.length) return;
  sel.innerHTML = options(ref.crops, { selected: sel.value || answers.get('marketCrop') || '', empty: t('selectCrop', 'Choose a crop') });
  if (answers.get('marketState') && !$('#market-state').value) $('#market-state').value = answers.get('marketState');
}

function choose(e) {
  e.preventDefault();
  const crop = $('#market-commodity').value;
  if (!crop) return render('#market-results', notice('error', t('selectCrop', 'Choose a crop'), ''));
  answers.set('marketCrop', crop);
  answers.set('marketState', $('#market-state').value);
  go('market');
}

async function load() {
  const commodity = answers.get('marketCrop');
  const state = answers.get('marketState') || '';
  render('#market-results', `<p class="muted">${esc(t('loading', 'Loading...'))}</p>`);
  try {
    const r = await api.get('/market/prices', { commodity, state });
    const refp = r.reference;
    const refText = refp.price_per_quintal.low === refp.price_per_quintal.high ? fmtRs(refp.price_per_quintal.low)
      : `${fmtRs(refp.price_per_quintal.low)} - ${fmtRs(refp.price_per_quintal.high)}`;
    const crop = cap(r.commodity);
    const live = r.source === 'live' && r.records.length;
    const refDetails = `<h3>${esc(crop)} reference price</h3><p><strong>${refText}</strong> per quintal - ${esc(refp.basis)}</p>
      ${refp.is_msp ? '<p class="small-print">MSP is the government support price for procurement. Mandi prices can be higher or lower.</p>' : ''}`;
    let card;
    if (live) {
      card = resultCard({
        tone: 'ok',
        verdict: t('vPriceLive', '{crop}: mandi prices are mostly around {price} per quintal.', { crop, price: fmtRs(r.summary.modal_median) }),
        next: [t('nextPriceLive', 'Prices differ by market and quality. Compare a few markets before you sell.')],
        badges: ['live'],
        details: `<p>${r.summary.markets} markets. Modal price range: ${fmtRs(r.summary.modal_min)} - ${fmtRs(r.summary.modal_max)} per quintal. ${esc(r.source_name)}.</p>
          <p class="small-print">${esc(r.note)}</p>
          <div class="table-wrap"><table><thead><tr><th>Market</th><th>District, state</th><th>Variety</th><th>Date</th><th class="num">Min</th><th class="num">Max</th><th class="num">Modal</th></tr></thead><tbody>
          ${r.records.map((x) => `<tr><td>${esc(x.market)}</td><td>${esc(x.district)}, ${esc(x.state)}</td><td>${esc(x.variety)}</td><td>${esc(x.arrival_date)}</td>
            <td class="num">${fmtRs(x.min_price)}</td><td class="num">${fmtRs(x.max_price)}</td><td class="num"><strong>${fmtRs(x.modal_price)}</strong></td></tr>`).join('')}
          </tbody></table></div>${refDetails}`,
      });
    } else {
      card = resultCard({
        tone: 'neutral',
        verdict: refp.is_msp
          ? t('vPriceMsp', '{crop}: {price} per quintal. This is the government support price (MSP), not today\'s mandi price.', { crop, price: refText })
          : t('vPriceRef', '{crop}: {price} per quintal. This is a reference price, not today\'s mandi price.', { crop, price: refText }),
        next: [t('nextPriceRef', 'Ask at your nearest mandi for today\'s price before you sell.')],
        badges: ['reference'],
        details: `${refDetails}<p class="small-print">${esc(r.note)}</p>`,
      });
    }
    render('#market-results', card);
    rememberGuestResult('Market price', `${crop}: ${refText} per quintal`, live ? 'Live mandi data' : 'Reference price, not today\'s mandi price');
  } catch (err) {
    render('#market-results', friendlyErrorBox(err));
  }
}
