// Session + shared state. The auth token is persisted in localStorage and
// restored on every page load, then verified with /auth/me before use.
const KEYS = {
  token: 'agriverse.token',
  user: 'agriverse.user',
  land: 'agriverse.activeLand',
  lang: 'agriverse.lang',
  remember: 'agriverse.rememberedUser',
  entry: 'agriverse.entryChoice',      // farmer | home_grower | guest - chosen on the start screen
  history: 'agriverse.deviceHistory',  // recent guest results, kept on this device only
  answers: 'agriverse.answers',        // previous answers (crop, place, water...) used as defaults
  guide: 'agriverse.guideDone',
};

function read(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}
function write(key, value) {
  try {
    if (value === null || value === undefined) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch { /* storage unavailable (private mode) - session lives in memory only */ }
}

export const session = {
  token: read(KEYS.token),
  user: (() => { try { return JSON.parse(read(KEYS.user) || 'null'); } catch { return null; } })(),
  lands: [],
  activeLandId: read(KEYS.land),

  get loggedIn() { return Boolean(this.token && this.user); },
  get isAdmin() { return this.user?.role === 'admin'; },
  get accountType() { return this.user?.account_type || null; },
  get isHomeGrower() { return this.user?.account_type === 'home_grower'; },
  get isFarmerAccount() { return this.user?.role === 'farmer' && this.user?.account_type === 'farmer'; },
  // UI convenience only - the server decides access on every request (require_verified_farmer).
  get isVerifiedFarmer() { return Boolean(this.user?.is_verified_farmer); },

  set(token, user) {
    this.token = token;
    this.user = user;
    write(KEYS.token, token);
    write(KEYS.user, JSON.stringify(user));
  },
  setUser(user) {
    this.user = user;
    write(KEYS.user, JSON.stringify(user));
  },
  clear() {
    this.token = null;
    this.user = null;
    this.lands = [];
    write(KEYS.token, null);
    write(KEYS.user, null);
  },
  setLands(lands) {
    this.lands = lands;
    if (!lands.some((l) => l.land_id === this.activeLandId)) this.setActiveLand(lands[0]?.land_id || null);
  },
  setActiveLand(id) {
    this.activeLandId = id;
    write(KEYS.land, id);
  },
  get activeLand() { return this.lands.find((l) => l.land_id === this.activeLandId) || null; },
};

export const prefs = {
  get lang() { return read(KEYS.lang) || 'en'; },
  set lang(v) { write(KEYS.lang, v); },
  get rememberedUser() { return read(KEYS.remember); },
  set rememberedUser(v) { write(KEYS.remember, v); },
  get entryChoice() { return read(KEYS.entry); },
  set entryChoice(v) { write(KEYS.entry, v); },
  get guideDone() { return read(KEYS.guide) === '1'; },
  set guideDone(v) { write(KEYS.guide, v ? '1' : null); },
};

// Previous answers on this device, so the same question is not asked twice (e.g. weather place, market crop).
export const answers = {
  all() { try { return JSON.parse(read(KEYS.answers) || '{}'); } catch { return {}; } },
  get(key) { return this.all()[key] ?? null; },
  set(key, value) {
    const a = this.all();
    if (value === null || value === undefined || value === '') delete a[key]; else a[key] = value;
    write(KEYS.answers, JSON.stringify(a));
  },
};

// ---------------------------------------------------------------- device-only history (guest mode)
// Recent results are kept in this browser's localStorage only. Nothing here is sent to the server.
const HISTORY_MAX = 20;

export const deviceHistory = {
  list() {
    try { return JSON.parse(read(KEYS.history) || '[]'); } catch { return []; }
  },
  add(kind, title, detail = '') {
    const items = [{ kind, title: String(title).slice(0, 120), detail: String(detail).slice(0, 240), at: new Date().toISOString() }, ...this.list()];
    write(KEYS.history, JSON.stringify(items.slice(0, HISTORY_MAX)));
    emit('history:changed');
  },
  clear() {
    write(KEYS.history, null);
    emit('history:changed');
  },
};

// Remember a result on the device only when nobody is logged in (accounts keep server-side history).
export function rememberGuestResult(kind, title, detail) {
  if (!session.loggedIn) deviceHistory.add(kind, title, detail);
}

// Tiny pub/sub so pages can react to login/logout and land changes.
const listeners = {};
export function on(event, fn) { (listeners[event] ||= []).push(fn); }
export function emit(event, data) { (listeners[event] || []).forEach((fn) => fn(data)); }
