// Translation lookup shared by every module (kept separate from app.js to avoid import cycles).
// Missing keys fall back to English, then to the given fallback text.
import { TRANSLATIONS } from './translations.js';
import { prefs } from './state.js';

// t('vHealthy', 'Your {crop} leaf looks healthy.', { crop: 'Tomato' })
export function t(key, fallback, vars) {
  const lang = prefs.lang;
  let s = TRANSLATIONS[lang]?.[key] || TRANSLATIONS.en?.[key] || fallback || key;
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.split(`{${k}}`).join(String(v ?? ''));
  return s;
}

export function applyTranslations(root = document) {
  document.documentElement.lang = prefs.lang;
  root.querySelectorAll('.lang-select').forEach((s) => { s.value = prefs.lang; });
  root.querySelectorAll('[data-i18n]').forEach((el) => {
    if (!el.dataset.i18nDefault) el.dataset.i18nDefault = el.textContent;
    el.textContent = t(el.dataset.i18n, el.dataset.i18nDefault);
  });
  root.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
    if (!el.dataset.i18nPlaceholderDefault) el.dataset.i18nPlaceholderDefault = el.getAttribute('placeholder') || '';
    el.setAttribute('placeholder', t(el.dataset.i18nPlaceholder, el.dataset.i18nPlaceholderDefault));
  });
  root.querySelectorAll('[data-i18n-label]').forEach((el) => {
    if (!el.dataset.i18nLabelDefault) el.dataset.i18nLabelDefault = el.getAttribute('aria-label') || '';
    el.setAttribute('aria-label', t(el.dataset.i18nLabel, el.dataset.i18nLabelDefault));
  });
}
