// Entry screen: three ways to use AgriVerse. The choice is remembered on this device only;
// what each visitor may do is decided by the server (guest / registered / verified farmer).
import { session, prefs } from '../state.js';
import { $$ } from '../ui.js';
import { go } from '../app.js';
import { preselectRegister } from './account.js';

export function init() {
  $$('[data-entry]').forEach((b) => b.addEventListener('click', () => choose(b.dataset.entry)));
}

function choose(choice) {
  prefs.entryChoice = choice;
  if (choice === 'guest') return go('home');
  if (session.loggedIn) return go('account');
  preselectRegister(choice);
  go('account');
}
