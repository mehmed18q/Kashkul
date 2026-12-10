/* The snippet editor: add text by hand or edit an entry's title, note, content and format. */
(() => {
  'use strict';
  const { h, icon, $ } = U;
  const { FORMATS, CHOOSABLE, describe } = ViewModel;
  const { Sheet, Toast } = Overlays;
  const t = (key, params) => I18n.t(key, params);

  function create({ actions }) {
    const dialog = $('#entry-dialog');
    let editing = null; // the full entry being edited, or null for a new snippet
    let format = 'auto';

    function formatChoices(chosen) {
      return CHOOSABLE.map((name) => {
        const info = name === 'auto' ? { icon: 'sparkles', label: 'Automatic' } : FORMATS[name];
        return h`<button type="button" class="format-choice" data-format="${name}" data-choice="${name}" aria-pressed="${name === chosen}">
          ${icon(info.icon)}${t(info.label)}</button>`;
      });
    }

    function body(entry) {
      const image = entry?.kind === 'image';
      return h`<form method="dialog" novalidate>
        ${Sheet.head(entry ? 'edit' : 'bookmark', entry ? t('Edit entry') : t('New snippet'), entry ? '' : t('Kept until you delete it, and found by its title'))}
        <div class="sheet-body"><div class="form-grid">
          <label class="field span-2"><span class="label">${t('Title')}<span class="optional">${t('optional')}</span></span>
            <input name="title" maxlength="200" value="${entry?.title || ''}" placeholder="${t('e.g. Restart the staging pods')}" autocomplete="off" /></label>
          ${image ? '' : h`<label class="field span-2" id="content-field"><span class="label">${t('Content')}</span>
            <textarea name="text" class="content-input" spellcheck="false" placeholder="${t('Paste or type what you want to keep…')}">${entry?.text || ''}</textarea>
            <span class="field-meta"><span class="error-text" id="content-error"></span><span id="content-count"></span></span></label>
          <div class="field span-2"><span class="label">${t('Format')}</span><div class="format-picker" id="format-picker">${formatChoices(format)}</div></div>`}
          <label class="field span-2"><span class="label">${t('Note')}<span class="optional">${t('optional')}</span></span>
            <textarea name="note" class="note-input" maxlength="4000" placeholder="${t('What it is for, when to use it…')}">${entry?.note || ''}</textarea></label>
          <label class="toggle-row span-2"><span class="text"><span>${t('Pin')}</span><small>${t('Pinned entries are listed first in the quick picker.')}</small></span>
            <span class="switch"><input type="checkbox" name="pinned" ${entry?.pinned ? 'checked' : ''} /><span></span></span></label>
        </div></div>
        <footer class="sheet-foot"><span class="editor-foot-note"><kbd>Ctrl</kbd>+<kbd>Enter</kbd> ${t('saves')}</span><span class="spacer"></span>
          <button class="button" data-dismiss>${t('Cancel')}</button>
          <button class="button primary" id="entry-save">${icon('check')}${t('Save')}</button></footer>
      </form>`;
    }

    function updateContentState() {
      const text = dialog.querySelector('[name=text]');
      if (!text) return;
      const mono = format === 'auto' ? describe({ kind: 'text', format: guess(text.value) }).mono : !!FORMATS[format]?.mono;
      text.classList.toggle('mono', mono);
      $('#content-count').textContent = text.value ? t('{n} characters', { n: I18n.num(text.value.length) }) : '';
    }

    /** A rough client-side guess, only to choose a monospace font while typing. */
    function guess(text) {
      const value = text.trim();
      if (/^(\$ |sudo |git |docker |kubectl |npm |pip |cd |ls |curl |ssh )/.test(value) || /\s(\||&&)\s/.test(value)) return 'command';
      if (/^[{[]/.test(value) || /[;{}]\s*$/m.test(value)) return 'code';
      return 'text';
    }

    async function save() {
      const form = dialog.querySelector('form');
      const data = {
        title: form.elements.title.value,
        note: form.elements.note.value,
        pinned: form.elements.pinned.checked,
      };
      if (form.elements.text) {
        if (!form.elements.text.value.trim()) {
          $('#content-field').classList.add('invalid');
          $('#content-error').textContent = t('Write or paste something to keep.');
          form.elements.text.focus();
          return;
        }
        data.text = form.elements.text.value;
        data.format = format;
      }
      const result = editing
        ? await Native.call('entry.update', { id: editing.id, ...data })
        : await Native.call('entry.add', data);
      if (!result.ok) {
        Toast.show({ tone: 'err', title: t('Not saved'), body: actions.describeError(result.error) });
        return;
      }
      dialog.close();
      Toast.show({ tone: 'ok', title: editing ? t('Changes saved') : t('Snippet saved'), timeout: 2200 });
      if (!editing) actions.select(result.id);
    }

    async function open(id = null) {
      editing = null;
      if (id) {
        const result = await Native.call('entry.get', { id });
        if (!result.ok) return;
        if (result.entry.kind === 'secret') return actions.editSecret(id);
        if (result.entry.kind === 'card') return actions.editCard(id);
        editing = result.entry;
      }
      format = editing?.formatLocked ? editing.format : 'auto';
      Sheet.open(dialog, body(editing), { onClose: () => (editing = null) });
      const form = dialog.querySelector('form');
      form.addEventListener('submit', (event) => event.preventDefault());
      $('#entry-save').onclick = (event) => {
        event.preventDefault();
        save();
      };
      form.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
          event.preventDefault();
          save();
        }
      });
      form.elements.text?.addEventListener('input', () => {
        $('#content-field').classList.remove('invalid');
        $('#content-error').textContent = '';
        updateContentState();
      });
      $('#format-picker')?.addEventListener('click', (event) => {
        const choice = event.target.closest('[data-choice]');
        if (!choice) return;
        format = choice.dataset.choice;
        dialog.querySelectorAll('[data-choice]').forEach((b) => b.setAttribute('aria-pressed', String(b === choice)));
        updateContentState();
      });
      updateContentState();
      (editing ? form.elements.title : form.elements.text || form.elements.title).focus();
    }

    return { open };
  }

  window.EntryForm = { create };
})();
