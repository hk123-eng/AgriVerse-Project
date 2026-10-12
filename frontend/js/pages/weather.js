// Weather: answer first for a known place (last place used, the active land, or the account's district);
// the place is asked only when none is known. Everything else is under "See more details".
import { api } from '../api.js';
import { session, prefs, on, rememberGuestResult, answers } from '../state.js';
import { $, $$, esc, icon, render, busy, levelBadge, riskBadge, cap, fmtDate, basis, showFormError, options, resultCard, friendlyErrorBox } from '../ui.js';
import { t } from '../i18n.js';
import { ref, go } from '../app.js';

function weatherIcon(code) {
  if (code == null) return 'thermometer';
  if (code === 0 || code === 1) return 'sun';
  if (code === 2) return 'cloud-sun';
  if (code === 3) return 'cloud';
  if (code === 45 || code === 48) return 'cloud-fog';
  if (code >= 51 && code <= 57) return 'cloud-drizzle';
  if ((code >= 61 && code <= 67) || (code >= 80 && code <= 82)) return 'cloud-rain';
  if (code >= 71 && code <= 77) return 'cloud-snow';
  if (code >= 95) return 'cloud-lightning';
  return 'cloud';
}

function dayName(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(`${prefs.lang}-IN`, { weekday: 'long', day: 'numeric', month: 'short' });
}

export function init() {
  $('#weather-form').addEventListener('submit', fromForm);
  $('#weather-update-btn').addEventListener('click', () => load());
  on('ref:loaded', fillCrops);
}

function showStep(name) {
  $$('#page-weather [data-step]').forEach((el) => el.classList.toggle('hidden', el.dataset.step !== name));
}

// The place to use without asking: the last one chosen here, else the active land with a location, else the district.
function knownPlace() {
  const saved = answers.get('weatherPlace');
  if (saved?.land_id && session.lands.some((l) => l.land_id === saved.land_id)) return saved;
  if (saved?.city) return saved;
  const land = session.activeLand;
  if (land && (land.location || (land.latitude != null && land.longitude != null))) return { land_id: land.land_id };
  if (session.user?.district) return { city: session.user.district };
  return null;
}

export function show(step) {
  fillCrops();
  if (step === 'place') {
    showStep('place');
    const saved = answers.get('weatherPlace');
    if (saved?.city && !$('#weather-city').value) $('#weather-city').value = saved.city;
    return;
  }
  if (!knownPlace()) return go('weather/place', { replace: true });
  showStep('answer');
  load();
}

function fillCrops() {
  const sel = $('#weather-crop');
  if (sel.dataset.filled || !ref.crops.length) return;
  sel.innerHTML = options(ref.crops, { empty: t('anyCrop', 'Any crop') });
  sel.dataset.filled = '1';
}

function fromForm(e) {
  e.preventDefault();
  showFormError('#weather-error', null);
  const land = session.loggedIn ? $('#weather-land').value : '';
  const city = $('#weather-city').value.trim();
  if (!land && !city) return showFormError('#weather-error', t('errPlace', 'Type the name of your village, town or city.'));
  answers.set('weatherPlace', land ? { land_id: land } : { city });
  go('weather');
}

async function load() {
  const place = knownPlace();
  if (!place) return;
  render('#weather-results', `<p class="muted">${esc(t('loading', 'Loading...'))}</p>`);
  try {
    const r = await busy($('#weather-update-btn'), () => api.get('/weather/report', {
      land_id: place.land_id, city: place.land_id ? '' : place.city, crop: $('#weather-crop').value, stage: $('#weather-stage').value,
    }), t('loading', 'Loading...'));
    renderReport(r);
    rememberGuestResult('Weather', r.location, `${r.alerts.length} alert${r.alerts.length === 1 ? '' : 's'} in the next 7 days`);
  } catch (err) {
    render('#weather-results', err.status === 503
      ? friendlyErrorBox({ message: t('weatherUnavailable', 'The weather service is not available right now. Please try again later.') }, t('weatherUnavailableTitle', 'Weather not available'))
      : friendlyErrorBox(err, t('errWeather', 'Could not get the weather')));
  }
}

function renderReport(r) {
  const c = r.current;
  const first = r.alerts[0];
  const sprayIdx = r.spray_windows.findIndex((s) => s.suitable);
  const sprayLine = sprayIdx >= 0
    ? t('sprayDay', 'Good day to spray: {day}.', { day: sprayIdx === 0 ? t('today', 'today') : dayName(r.daily[sprayIdx].date) })
    : t('noSprayDay', 'No good day to spray in the next 7 days.');
  const alerts = r.alerts.length
    ? r.alerts.map((a) => `<li class="notice ${a.level === 'severe' ? 'notice-error' : ''}" style="margin-bottom:0.5rem;">${icon(a.level === 'severe' ? 'octagon-alert' : 'triangle-alert')}
        <div><p class="notice-label">${esc(a.title)} - ${esc(fmtDate(a.date))} ${levelBadge(a.level === 'severe' ? 'severe' : 'warning', a.level === 'severe' ? 'Severe' : 'Warning')}</p>
        <p>${esc(a.detail)}</p><p><strong>Action:</strong> ${esc(a.action)}</p></div></li>`).join('')
    : `<li>${esc(t('vWeatherOk', 'No extreme weather in the next 7 days.'))}</li>`;
  const days = r.daily.map((d, i) => {
    const spray = r.spray_windows[i];
    return `<div class="day"><div class="d">${i === 0 ? esc(t('today', 'today')) : esc(new Date(d.date).toLocaleDateString(`${prefs.lang}-IN`, { weekday: 'short', day: 'numeric' }))}</div>
      ${icon(weatherIcon(d.weather_code))}<div class="t">${Math.round(d.temp_max)}&deg; / ${Math.round(d.temp_min)}&deg;</div>
      <div>${esc(d.weather)}</div><div>Rain ${d.rain_mm} mm${d.rain_probability != null ? ` (${d.rain_probability}%)` : ''}</div>
      <div>Wind ${Math.round(d.wind_max_kmh ?? 0)} km/h</div>
      <div style="margin-top:0.25rem;">${spray.suitable ? levelBadge('ok', 'Spray OK') : levelBadge('medium', 'No spray')}</div></div>`;
  }).join('');
  const irr = r.irrigation;
  render('#weather-results', resultCard({
    tone: first ? (first.level === 'severe' ? 'danger' : 'warn') : 'ok',
    verdict: first ? t('vWeatherAlert', '{alert} expected on {day}.', { alert: first.title, day: dayName(first.date) })
      : t('vWeatherOk', 'No extreme weather in the next 7 days.'),
    next: [irr.advice, sprayLine],
    badges: ['live', 'rule'],
    details: `<h3>${icon(weatherIcon(null))} ${esc(r.location)}</h3>
      <p>${Math.round(c.temperature)}&deg;C, ${esc(c.weather)} (feels ${Math.round(c.feels_like)}&deg;C). Humidity ${c.humidity}%. Wind ${Math.round(c.wind_kmh)} km/h. Rain now ${c.precipitation} mm.</p>
      <p class="small-print">Source: ${esc(r.source)}</p>
      <h3>Alerts</h3><ul class="list-plain">${alerts}</ul>
      <p class="small-print">Thresholds: heavy rain 64.5 mm/day (IMD), heat 40 C, extreme heat 45 C, cold 4 C, frost 2 C, strong wind gusts 40 km/h.</p>
      <h3>7-day forecast</h3><div class="forecast">${days}</div>
      <p class="small-print">Spray OK = wind under 15 km/h, under 1 mm rain, rain chance under 40% and no rain of 5 mm or more the next day.</p>
      <h3>Watering ${levelBadge(irr.status === 'irrigate' ? 'high' : irr.status === 'monitor' ? 'medium' : 'ok', cap(irr.status))}</h3>
      <dl class="kv"><dt>Crop water use (3 days)</dt><dd>${irr.crop_water_use_3day_mm} mm (Kc ${irr.kc} x ET0 ${irr.et0_3day_mm} mm)</dd>
        <dt>Useful rain (3 days)</dt><dd>${irr.effective_rain_3day_mm} mm</dd><dt>Shortfall</dt><dd>${irr.deficit_mm} mm</dd></dl>
      ${basis(irr.basis)}
      <h3>Disease risk from weather (next 72 hours)</h3>
      <div class="table-wrap"><table><thead><tr><th>Disease group</th><th>Risk</th><th>Why</th></tr></thead><tbody>
      ${r.disease_risk.map((d) => `<tr><td>${esc(d.label)}</td><td>${riskBadge(d.risk)}</td><td>${esc(d.reason)}</td></tr>`).join('')}</tbody></table></div>
      <h3>Farming advice</h3><ul>${r.advice.map((a) => `<li><strong>${esc(a.title)}:</strong> ${esc(a.text)}</li>`).join('')}</ul>
      ${basis(r.basis)}`,
  }));
}
