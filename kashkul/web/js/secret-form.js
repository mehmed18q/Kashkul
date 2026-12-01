/* The password editor: title, username, the secret itself (with a generator and
 * a strength meter), address and note. The value is sent once, to be encrypted;
 * editing never shows the stored value unless the eye is pressed. */
(() => {
  'use strict';
  const { h, icon, $, debounce } = U;
  const { Sheet, Toast } = Overlays;
  const t = (key, params) => I18n.t(key, params);
  const STRENGTH = ['Very weak', 'Weak', 'Fair', 'Strong', 'Excellent'];

  function create({ actions }) {
    const dialog = $('#secret-dialog');
    let editing = null;
    const field = (name) => dialog.querySelector(`[name="${name}"]`);

    function vaultNote() {
      const vault = Store.state.status.vault || {};
      if (vault.provider === 'file') {
        return h`<div class="vault-note warn">${icon('alert')}<span>${t('No system keyring was found, so the encryption key is a private file in your data folder. Anyone who can read your files can read these passwords.')}</span></div>`;
      }
      return h`<div class="vault-note">${icon('shield')}<span>${t('Encrypted with AES-256. The key lives in your system keyring (GNOME Keyring), never in Kashkul’s files.')}</span></div>`;
    }

    function body(entry) {
      return h`<form method="dialog" novalidate autocomplete="off">
        ${Sheet.head('key', entry ? t('Edit password') : t('New password'), t('Hidden everywhere until you press the eye'))}
        <div class="sheet-body"><div class="form-grid">
          <label class="field span-2" id="title-field"><span class="label">${t('Title')}</span>
            <input name="title" maxlength="200" value="${entry?.title || ''}" placeholder="${t('e.g. GitLab, Bank, Wi-Fi at home')}" />
            <span class="error-text" id="title-error"></span></label>
          <label class="field span-2"><span class="label">${t('Username')}<span class="optional">${t('optional')}</span></span>
            <input name="username" class="ltr-input" maxlength="200" value="${entry?.username || ''}" spellcheck="false" /></label>
          <div class="field span-2" id="value-field"><span class="label">${t('Password')}</span>
            <div class="password-row">
              <span class="password-input">
                <input name="value" type="password" spellcheck="false" autocomplete="new-password"
                  placeholder="${entry ? t('Leave empty to keep the current password') : ''}" />
                <button type="button" class="icon-button" id="value-eye" title="${t('Show password')}">${icon('eye')}</button>
              </span>
              <button type="button" class="button" id="generate">${icon('sparkles')}${t('Generate')}</button>
            </div>
            <div class="generator" id="generator" hidden>
              <label>${t('Length')} <input type="range" id="gen-length" min="8" max="64" value="20" /> <strong id="gen-length-value" dir="ltr">20</strong></label>
              <label><input type="checkbox" id="gen-digits" checked />${t('Digits')}</label>
              <label><input type="checkbox" id="gen-symbols" checked />${t('Symbols')}</label>
            </div>
            <div class="strength" id="strength" data-score="" hidden><span class="strength-bars"><span></span><span></span><span></span><span></span></span><span id="strength-label"></span></div>
            <span class="error-text" id="value-error"></span>
          </div>
          <label class="field span-2"><span class="label">${t('Website or address')}<span class="optional">${t('optional')}</span></span>
            <input name="url" class="ltr-input" maxlength="2000" value="${entry?.url || ''}" placeholder="https://" spellcheck="false" /></label>
          <label class="field span-2"><span class="label">${t('Note')}<span class="optional">${t('optional')}</span></span>
            <textarea name="note" class="note-input" maxlength="4000">${entry?.note || ''}</textarea></label>
          <label class="toggle-row span-2"><span class="text"><span>${t('Pin')}</span><small>${t('Pinned entries are listed first in the quick picker.')}</small></span>
            <span class="switch"><input type="checkbox" name="pinned" ${entry?.pinned ? 'checked' : ''} /><span></span></span></label>
          <div class="span-2">${vaultNote()}</div>
        </div></div>
        <footer class="sheet-foot"><span class="spacer"></span>
          <button class="button" data-dismiss>${t('Cancel')}</button>
          <button class="button primary" id="secret-save">${icon('lock')}${t('Save securely')}</button></footer>
      </form>`;
    }

    const measure = debounce(async () => {
      const value = field('value')?.value || '';
      const meter = $('#strength');
      if (!meter) return;
      meter.hidden = !value;
      if (!value) return;
      const result = await Native.call('password.strength', { value });
      meter.dataset.score = String(result.score);
      $('#strength-label').textContent = `${t(STRENGTH[result.score])} · ${t('{n} bits', { n: I18n.num(Math.round(result.bits)) })}`;
    }, 120);

    async function generate() {
      $('#generator').hidden = false;
      const length = Number($('#gen-length').value);
      $('#gen-length-value').textContent = String(length);
      const result = await Native.call('password.generate', {
        length,
        digits: $('#gen-digits').checked,
        symbols: $('#gen-symbols').checked,
      });
      const input = field('value');
      input.value = result.password;
      input.type = 'text';
      $('#value-eye').innerHTML = `${icon('eye-off')}`;
      clearError('value');
      measure();
    }

    function clearError(name) {
      $(`#${name}-field`)?.classList.remove('invalid');
      const error = $(`#${name}-error`);
      if (error) error.textContent = '';
    }

    function invalid(name, message) {
      $(`#${name}-field`).classList.add('invalid');
      $(`#${name}-error`).textContent = message;
      field(name).focus();
    }

    async function save() {
      if (!field('title').value.trim()) return invalid('title', t('Give it a title, so you can find it.'));
      if (!editing && !field('value').value) return invalid('value', t('Type a password or generate one.'));
      const button = $('#secret-save');
      button.disabled = true;
      const result = await Native.call('secret.save', {
        id: editing?.id,
        title: field('title').value,
        username: field('username').value,
        url: field('url').value,
        note: field('note').value,
        pinned: field('pinned').checked,
        ...(field('value').value ? { value: field('value').value } : {}),
      });
      button.disabled = false;
      if (!result.ok) {
        Toast.show({ tone: 'err', title: t('Not saved'), body: actions.describeError(result.error) });
        return;
      }
      field('value').value = ''; // do not keep the value in the page longer than needed
      dialog.close();
      Toast.show({ tone: 'ok', title: editing ? t('Password updated') : t('Password saved'), timeout: 2200 });
      if (!editing) {
        if (Store.state.ui.view !== 'secrets') actions.view('secrets');
        actions.select(result.id);
      }
    }

    async function open(id = null) {
      editing = null;
      if (id) {
        const result = await Native.call('entry.get', { id });
        if (!result.ok) return;
        editing = result.entry;
      }
      Sheet.open(dialog, body(editing), {
        onClose: () => {
          editing = null;
          const value = field('value');
          if (value) value.value = '';
        },
      });
      const form = dialog.querySelector('form');
      form.addEventListener('submit', (event) => event.preventDefault());
      form.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' && (event.ctrlKey || event.metaKey || event.target.tagName === 'INPUT')) {
          event.preventDefault();
          save();
        }
      });
      $('#secret-save').onclick = (event) => {
        event.preventDefault();
        save();
      };
      $('#value-eye').onclick = () => {
        const input = field('value');
        input.type = input.type === 'password' ? 'text' : 'password';
        $('#value-eye').innerHTML = `${icon(input.type === 'password' ? 'eye' : 'eye-off')}`;
      };
      $('#generate').onclick = generate;
      $('#generator').addEventListener('input', (event) => {
        if (event.target.id === 'gen-length') $('#gen-length-value').textContent = event.target.value;
      });
      $('#generator').addEventListener('change', generate);
      field('value').addEventListener('input', () => {
        clearError('value');
        measure();
      });
      field('title').addEventListener('input', () => clearError('title'));
      field('title').focus();
    }

    return { open };
  }

  window.SecretForm = { create };
})();
