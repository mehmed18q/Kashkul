/* The card editor: a title, then fields the user names, optionally in groups.
 * The fields can also be edited as text ("* Group:" and "- Name: value" lines),
 * which is how a card written elsewhere is pasted in. The Application converts
 * between the two (kashkul/core/cards.py), so the text has one reading. */
(() => {
  'use strict';
  const { h, icon, $ } = U;
  const { Sheet, Toast } = Overlays;
  const t = (key, params) => I18n.t(key, params);
  const EXAMPLE = '* Work:\n- Employee ID: 4512\n- Email: me@example.com\n* Bank:\n- Account: 0123456789';

  function create({ actions }) {
    const dialog = $('#card-dialog');
    let editing = null; // the full card being edited, or null for a new one
    let groups = []; // [{title, fields: [{name, value}]}], kept in step with the inputs
    let mode = 'fields';
    const blankField = () => ({ name: '', value: '' });
    const blankGroup = () => ({ title: '', fields: [blankField()] });
    const field = (name) => dialog.querySelector(`[name="${name}"]`);
    const hasContent = () => groups.some((group) => group.fields.some((item) => item.name.trim() || item.value.trim()));

    function groupMarkup(group, g) {
      return h`<section class="card-edit-group" data-group="${g}">
        <div class="card-edit-head">
          <input class="input" data-role="title" value="${group.title}" maxlength="200" dir="auto"
            placeholder="${t('Group name (optional)')}" aria-label="${t('Group name (optional)')}" />
          <button type="button" class="icon-button danger" data-role="remove-group" title="${t('Remove group')}" aria-label="${t('Remove group')}">${icon('trash')}</button>
        </div>
        ${group.fields.map(
          (item, f) => h`<div class="card-edit-row" data-field="${f}">
            <input class="input" data-role="name" value="${item.name}" maxlength="200" dir="auto" placeholder="${t('Name')}" aria-label="${t('Name')}" />
            <input class="input" data-role="value" value="${item.value}" maxlength="1000" dir="auto" spellcheck="false" placeholder="${t('Value')}" aria-label="${t('Value')}" />
            <button type="button" class="icon-button" data-role="remove-field" title="${t('Remove field')}" aria-label="${t('Remove field')}">${icon('close')}</button>
          </div>`
        )}
        <button type="button" class="link-button card-edit-add" data-role="add-field">${icon('plus')}${t('Add field')}</button>
      </section>`;
    }

    function renderGroups(focus = '') {
      const root = $('#card-groups');
      root.innerHTML = String(h`${groups.map(groupMarkup)}`);
      if (focus) root.querySelector(focus)?.focus();
    }

    function body(entry) {
      return h`<form method="dialog" novalidate autocomplete="off">
        ${Sheet.head('card', entry ? t('Edit card') : t('New card'), t('Name each field yourself; every value copies with one click'))}
        <div class="sheet-body"><div class="form-grid">
          <label class="field span-2" id="card-title-field"><span class="label">${t('Title')}</span>
            <input name="title" maxlength="200" value="${entry?.title || ''}" placeholder="${t('e.g. My accounts, Company details')}" />
            <span class="error-text" id="card-title-error"></span></label>
          <div class="field span-2" id="card-fields-field">
            <div class="card-edit-label"><span class="label">${t('Fields')}</span>
              <div class="segmented" id="card-mode">
                <button type="button" data-mode="fields" aria-pressed="true">${icon('card')}${t('Fields')}</button>
                <button type="button" data-mode="text" aria-pressed="false">${icon('text')}${t('Text')}</button>
              </div>
            </div>
            <div class="card-edit-fields" id="card-fields-editor">
              <div class="card-edit-groups" id="card-groups"></div>
              <button type="button" class="button card-edit-add-group" data-role="add-group">${icon('plus')}${t('Add group')}</button>
            </div>
            <div class="card-edit-text" id="card-text-editor" hidden>
              <textarea name="text" class="content-input" spellcheck="false" placeholder="${EXAMPLE}"></textarea>
              <span class="hint">${t('One field per line, as “Name: value”. A line that starts with * begins a group.')}</span>
            </div>
            <span class="error-text" id="card-fields-error"></span>
          </div>
          <label class="field span-2"><span class="label">${t('Note')}<span class="optional">${t('optional')}</span></span>
            <textarea name="note" class="note-input" maxlength="4000">${entry?.note || ''}</textarea></label>
          <label class="toggle-row span-2"><span class="text"><span>${t('Pin')}</span><small>${t('Pinned entries are listed first in the quick picker.')}</small></span>
            <span class="switch"><input type="checkbox" name="pinned" ${entry?.pinned ? 'checked' : ''} /><span></span></span></label>
        </div></div>
        <footer class="sheet-foot"><span class="editor-foot-note"><kbd>Ctrl</kbd>+<kbd>Enter</kbd> ${t('saves')}</span><span class="spacer"></span>
          <button class="button" data-dismiss>${t('Cancel')}</button>
          <button class="button primary" id="card-save">${icon('check')}${t('Save')}</button></footer>
      </form>`;
    }

    // ---------------------------------------------------------------- errors

    function clearError(name) {
      $(`#card-${name}-field`)?.classList.remove('invalid');
      const error = $(`#card-${name}-error`);
      if (error) error.textContent = '';
    }

    function invalid(name, message) {
      $(`#card-${name}-field`).classList.add('invalid');
      $(`#card-${name}-error`).textContent = message;
      (name === 'title' ? field('title') : mode === 'text' ? field('text') : $('#card-groups input'))?.focus();
    }

    // ---------------------------------------------------------------- modes

    /** Adopt what the Application read from the text; its first plain line can name the card. */
    function adopt(result) {
      groups = result.groups?.length ? result.groups : [blankGroup()];
      if (result.title && !field('title').value.trim()) field('title').value = result.title;
      renderGroups();
    }

    async function setMode(next) {
      if (next === mode) return;
      if (next === 'text') {
        const result = await Native.call('card.format', { groups });
        field('text').value = result.text || '';
      } else {
        adopt(await Native.call('card.parse', { text: field('text').value }));
      }
      mode = next;
      $('#card-fields-editor').hidden = mode !== 'fields';
      $('#card-text-editor').hidden = mode !== 'text';
      dialog.querySelectorAll('[data-mode]').forEach((button) => button.setAttribute('aria-pressed', String(button.dataset.mode === mode)));
      clearError('fields');
      (mode === 'text' ? field('text') : $('#card-groups [data-role="name"]'))?.focus();
    }

    // ---------------------------------------------------------------- fields

    const at = (element) => ({
      g: Number(element.closest('[data-group]')?.dataset.group),
      f: Number(element.closest('[data-field]')?.dataset.field),
    });
    const inputAt = (g, f, role) => `[data-group="${g}"] [data-field="${f}"] [data-role="${role}"]`;

    function addField(g, index) {
      groups[g].fields.splice(index, 0, blankField());
      renderGroups(inputAt(g, index, 'name'));
    }

    function editInput(event) {
      const { role } = event.target.dataset;
      const { g, f } = at(event.target);
      if (!groups[g]) return;
      if (role === 'title') groups[g].title = event.target.value;
      else if ((role === 'name' || role === 'value') && groups[g].fields[f]) groups[g].fields[f][role] = event.target.value;
      clearError('fields');
    }

    function press(event) {
      const button = event.target.closest('button[data-role]');
      if (!button) return;
      const { g, f } = at(button);
      const run = {
        'add-group': () => {
          groups.push(blankGroup());
          renderGroups(`[data-group="${groups.length - 1}"] [data-role="title"]`);
        },
        'remove-group': () => {
          groups.splice(g, 1);
          if (!groups.length) groups.push(blankGroup());
          renderGroups();
        },
        'add-field': () => addField(g, groups[g].fields.length),
        'remove-field': () => {
          groups[g].fields.splice(f, 1);
          const left = groups[g].fields.length;
          renderGroups(left ? inputAt(g, Math.min(f, left - 1), 'name') : `[data-group="${g}"] [data-role="add-field"]`);
        },
      }[button.dataset.role];
      run?.();
    }

    /** Enter moves on as in a table: title → first name, name → value, value → next row (a new one at the end). */
    function advance(event) {
      if (event.key !== 'Enter' || event.ctrlKey || event.metaKey || event.isComposing) return;
      const { role } = event.target.dataset;
      if (!['title', 'name', 'value'].includes(role)) return;
      event.preventDefault();
      const { g, f } = at(event.target);
      const root = $('#card-groups');
      if (role === 'title') {
        if (groups[g].fields.length) root.querySelector(inputAt(g, 0, 'name'))?.focus();
        else addField(g, 0);
      } else if (role === 'name') {
        root.querySelector(inputAt(g, f, 'value'))?.focus();
      } else if (f === groups[g].fields.length - 1) {
        addField(g, f + 1);
      } else {
        root.querySelector(inputAt(g, f + 1, 'name'))?.focus();
      }
    }

    // ---------------------------------------------------------------- saving

    async function save() {
      const title = field('title').value;
      const params = { id: editing?.id, title, note: field('note').value, pinned: field('pinned').checked };
      if (mode === 'text') {
        params.text = field('text').value; // the Application may take the title from its first line
      } else {
        if (!title.trim()) return invalid('title', t('Give it a title, so you can find it.'));
        if (!hasContent()) return invalid('fields', t('Add at least one field.'));
        params.groups = groups;
      }
      const wasEditing = !!editing;
      const button = $('#card-save');
      button.disabled = true;
      const result = await Native.call('card.save', params);
      button.disabled = false;
      if (!result.ok) {
        const code = result.error?.code;
        if (code === 'title_required') return invalid('title', t('Give it a title, so you can find it.'));
        if (code === 'fields_required') return invalid('fields', t('Add at least one field.'));
        return Toast.show({ tone: 'err', title: t('Not saved'), body: actions.describeError(result.error) });
      }
      dialog.close();
      Toast.show({ tone: 'ok', title: wasEditing ? t('Changes saved') : t('Card saved'), timeout: 2200 });
      if (!wasEditing) {
        if (Store.state.ui.view !== 'cards') actions.view('cards');
        actions.select(result.id);
      }
    }

    async function open(id = null) {
      editing = null;
      if (id) {
        const result = await Native.call('entry.get', { id });
        if (!result.ok || result.entry.kind !== 'card') return;
        editing = result.entry;
      }
      mode = 'fields';
      groups = editing?.groups?.length ? JSON.parse(JSON.stringify(editing.groups)) : [blankGroup()];
      Sheet.open(dialog, body(editing), { onClose: () => (editing = null) });
      renderGroups();
      const form = dialog.querySelector('form');
      form.addEventListener('submit', (event) => event.preventDefault());
      form.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' || event.isComposing) return;
        if (event.ctrlKey || event.metaKey) {
          event.preventDefault();
          save();
        } else if (event.target === field('title')) {
          event.preventDefault();
          (mode === 'text' ? field('text') : $('#card-groups [data-role="name"]'))?.focus();
        }
      });
      $('#card-save').onclick = (event) => {
        event.preventDefault();
        save();
      };
      $('#card-mode').addEventListener('click', (event) => {
        const choice = event.target.closest('[data-mode]');
        if (choice) setMode(choice.dataset.mode);
      });
      const editor = $('#card-fields-editor');
      editor.addEventListener('input', editInput);
      editor.addEventListener('click', press);
      editor.addEventListener('keydown', advance);
      field('text').addEventListener('input', () => clearError('fields'));
      field('title').addEventListener('input', () => clearError('title'));
      field('title').focus();
    }

    return { open };
  }

  window.CardForm = { create };
})();
