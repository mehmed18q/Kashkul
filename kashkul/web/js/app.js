/* Composition root of the main window: builds the modules, owns the Actions
 * facade they share, renders the shell (title, toolbar, banners, status bar)
 * and wires shortcuts, theme and native events. */
(() => {
  'use strict';
  const { h, icon, $ } = U;
  const { Menu, Toast, Confirm, Sheet } = Overlays;
  const { VIEWS, SORTS } = ViewModel;
  const t = (key, params) => I18n.t(key, params);
  const call = (method, params) => Native.call(method, params);
  const media = matchMedia('(prefers-color-scheme: dark)');
  const REVEAL_TICK_MS = 1000;
  const ERRORS = {
    empty: 'There is nothing to save.',
    too_large: 'It is larger than the limit in Settings.',
    not_found: 'This entry no longer exists.',
    title_required: 'A title is required.',
    fields_required: 'Add at least one field.',
    internal: 'Something went wrong; see the log.',
  };
  const VAULT_ERRORS = {
    'keyring-locked': 'The keyring stayed locked. Unlock it to use passwords.',
    'provider-missing': 'The keyring that holds the key is not available. Start GNOME Keyring and try again.',
    'key-missing': 'The encryption key is missing from the keyring, so saved passwords cannot be opened.',
    'key-mismatch': 'The keyring holds a different key than the one these passwords were saved with.',
    'keyring-error': 'The keyring did not answer.',
    'key-invalid': 'The stored encryption key is damaged, so saved passwords cannot be opened.',
    'no-provider': 'No place to keep the encryption key was found.',
    tampered: 'This password could not be decrypted; the database may be damaged.',
  };

  // ------------------------------------------------------------------ actions
  /* Every user intention passes through here; modules never mutate state on their
   * own, so confirmations and feedback stay consistent. */
  const revealTimers = new Map();
  const actions = {
    view(view) {
      if (!VIEWS[view]) return;
      Store.ui({ view, selected: null, drawer: null });
      if (Store.settings.view !== view) actions.settings({ view });
      $('#timeline').scrollTop = 0;
    },
    search(text) {
      $('#search').value = text;
      Store.ui({ search: text, selected: null });
    },
    select(id, { details = false } = {}) {
      Store.ui({ selected: id, ...(details ? { drawer: id } : {}) });
      timeline.revealSelected();
    },
    async copy(id, part) {
      if (!id) return;
      const entry = Store.entry(id);
      const result = await call('entry.copy', { id, part });
      if (!result.ok) return actions.fail(t('Not copied'), result.error);
      timeline.flash(id);
      if (part === 'username') return Toast.show({ tone: 'ok', title: t('Username copied'), key: 'copy', timeout: 1800 });
      if (entry?.kind === 'secret' || result.clearsIn !== undefined) {
        const body = result.clearsIn ? t('The clipboard is cleared in {n} seconds.', { n: I18n.num(result.clearsIn) }) : '';
        return Toast.show({ tone: 'ok', title: t('Password copied'), body, key: 'copy', timeout: 2600 });
      }
      Toast.show({ tone: 'ok', title: t('Copied'), body: entry ? ViewModel.headline(entry).slice(0, 90) : '', key: 'copy', timeout: 1800 });
    },
    /** Copy one value of a card: field ``field`` of group ``group``. */
    async copyField(id, group, field) {
      const result = await call('entry.copy', { id, part: 'field', group, field });
      if (!result.ok) return actions.fail(t('Not copied'), result.error);
      const title = result.name ? t('{name} copied', { name: result.name }) : t('Copied');
      Toast.show({ tone: 'ok', title, body: result.value.slice(0, 90), key: 'copy', timeout: 1800 });
    },
    pin(ids, pinned) {
      call('entry.pin', { ids, pinned });
      Toast.show({ tone: 'ok', title: pinned ? t('Pinned') : t('Unpinned'), key: 'pin', timeout: 1600 });
    },
    async remove(ids) {
      if (!ids.length) return;
      const first = Store.entry(ids[0]);
      if (Store.settings.confirmDelete) {
        const answer = await Confirm.ask({
          title: ids.length === 1 ? t('Delete “{name}”?', { name: first ? ViewModel.headline(first).slice(0, 60) : '' }) : t('Delete {n} entries?', { n: I18n.num(ids.length) }),
          message: first?.kind === 'secret' ? t('The password is deleted with its entry. You can undo this for a minute.') : t('You can undo this for a minute.'),
          confirm: t('Delete'),
        });
        if (!answer) return;
      }
      const result = await call('entry.delete', { ids });
      if (ids.includes(Store.state.ui.drawer)) Store.ui({ drawer: null });
      actions.offerUndo(result.ids, result.ids.length === 1 ? t('Entry deleted') : t('{n} entries deleted', { n: I18n.num(result.ids.length) }));
    },
    offerUndo(ids, title) {
      if (!ids?.length) return;
      Toast.show({
        tone: 'ok',
        title,
        key: 'delete',
        timeout: 8000,
        actions: [{ label: t('Undo'), run: () => call('entry.restore', { ids }) }],
      });
    },
    async clearHistory() {
      const answer = await Confirm.ask({
        title: t('Clear the history?'),
        message: t('Everything copied that is not pinned, saved or titled is deleted. You can undo this for a minute.'),
        confirm: t('Clear history'),
      });
      if (!answer) return;
      const result = await call('history.clear');
      actions.offerUndo(result.ids, t('History cleared'));
    },
    edit(id) {
      const kind = Store.entry(id)?.kind;
      if (kind === 'secret') secretForm.open(id);
      else if (kind === 'card') cardForm.open(id);
      else entryForm.open(id); // also when the entry is not listed: it hands over by kind
    },
    editSecret(id) {
      secretForm.open(id);
    },
    editCard(id) {
      cardForm.open(id);
    },
    create(kind = 'text') {
      if (kind === 'secret') secretForm.open();
      else if (kind === 'card') cardForm.open();
      else entryForm.open();
    },
    async toggleReveal(id) {
      const revealed = Store.state.ui.revealed;
      if (revealed.has(id)) return actions.hide(id);
      const result = await call('secret.reveal', { id });
      if (!result.ok) return actions.fail(t('Cannot show the password'), result.error);
      const seconds = result.hideAfter;
      revealed.set(id, { value: result.value, left: 1, until: seconds ? Date.now() + seconds * 1000 : 0, seconds });
      if (seconds) {
        revealTimers.set(
          id,
          setInterval(() => {
            const item = revealed.get(id);
            if (!item) return;
            item.left = Math.max(0, (item.until - Date.now()) / (item.seconds * 1000));
            if (item.left <= 0) actions.hide(id);
            else Store.refresh();
          }, REVEAL_TICK_MS)
        );
      }
      Store.refresh();
    },
    hide(id) {
      clearInterval(revealTimers.get(id));
      revealTimers.delete(id);
      Store.state.ui.revealed.delete(id);
      Store.refresh();
    },
    hideAll() {
      [...Store.state.ui.revealed.keys()].forEach(actions.hide);
    },
    entryMenu(id, anchor) {
      const entry = Store.entry(id);
      if (!entry) return;
      const secret = entry.kind === 'secret';
      const copyLabel = secret ? t('Copy password') : entry.kind === 'card' ? t('Copy all') : t('Copy');
      Menu.open(anchor, [
        { icon: 'copy', label: copyLabel, shortcut: 'Enter', run: () => actions.copy(id) },
        secret && entry.username ? { icon: 'user', label: t('Copy username'), run: () => actions.copy(id, 'username') } : null,
        { icon: 'info', label: t('Details'), shortcut: 'Space', run: () => actions.select(id, { details: true }) },
        { icon: 'edit', label: entry.kind === 'image' ? t('Title and note…') : t('Edit…'), shortcut: 'E', run: () => actions.edit(id) },
        { icon: entry.pinned ? 'pin-off' : 'pin', label: entry.pinned ? t('Unpin') : t('Pin'), shortcut: 'P', run: () => actions.pin([id], !entry.pinned) },
        '-',
        { icon: 'trash', label: t('Delete'), shortcut: 'Del', danger: true, run: () => actions.remove([id]) },
      ].filter(Boolean));
    },
    /** Apply at once for a quick response, then adopt what the server kept: it
     * rejects invalid values (a limit out of range) and the page must show that. */
    async settings(patch) {
      Object.assign(Store.settings, patch);
      applySettings();
      Store.refresh();
      const result = await call('settings.update', patch);
      if (!result?.settings) return;
      Object.assign(Store.settings, result.settings);
      Store.refresh();
    },
    openUrl(url) {
      if (!url) return;
      call('shell.openUrl', { url: /^https?:\/\//i.test(url) ? url : `https://${url}` });
    },
    copyText(text) {
      call('shell.copyText', { text });
      Toast.show({ tone: 'ok', title: t('Copied'), key: 'copy', timeout: 1600 });
    },
    openPicker() {
      call('picker.open');
    },
    openSettings() {
      settingsForm.open();
    },
    describeError(error) {
      if (!error) return '';
      if (error.code === 'vault') return actions.describeVault(error.reason);
      return t(ERRORS[error.code] || ERRORS.internal);
    },
    describeVault(code) {
      return t(VAULT_ERRORS[code] || VAULT_ERRORS['keyring-error']);
    },
    fail(title, error) {
      Toast.show({ tone: 'err', title, body: actions.describeError(error) });
    },
  };

  // ------------------------------------------------------------------ modules
  const header = Header.create({ actions, systemDark: () => media.matches });
  const sidebar = Sidebar.create({ actions });
  const timeline = Timeline.create({ actions });
  const details = Details.create({ actions });
  const entryForm = EntryForm.create({ actions });
  const secretForm = SecretForm.create({ actions });
  const cardForm = CardForm.create({ actions });
  const settingsForm = SettingsForm.create({ actions });

  // ------------------------------------------------------------------ shell rendering
  let appliedLanguage = null;
  function applySettings() {
    const settings = Store.settings;
    const dark = settings.theme === 'dark' || (settings.theme === 'auto' && media.matches);
    document.body.dataset.theme = dark ? 'dark' : 'light';
    document.body.dataset.palette = settings.palette || 'ocean';
    document.body.dataset.density = settings.density || 'comfortable';
    if (appliedLanguage !== settings.language) {
      appliedLanguage = settings.language;
      I18n.setLanguage(settings.language);
    }
    header.render(settings, dark);
  }

  function renderShell() {
    const { status, ui, list } = Store.state;
    const spec = VIEWS[ui.view] || VIEWS.all;
    $('#page-title').textContent = t(spec.title);
    $('#page-subtitle').textContent = t(spec.subtitle);
    document.title = `${t(spec.title)} · ${t('Kashkul')}`;
    const search = ui.search.trim();
    $('#result-count').textContent = !list.loaded
      ? ''
      : search
        ? t('{n} matches', { n: I18n.num(list.total) })
        : list.total > list.entries.length
          ? t('Showing {shown} of {n}', { shown: I18n.num(list.entries.length), n: I18n.num(list.total) })
          : t('{n} entries', { n: I18n.num(list.total) });
    $('#sort-label').textContent = t(SORTS[status.settings.sort] || SORTS.recent);
    $('#clear-history').hidden = ui.view !== 'all' || !!search || !list.total;

    const recording = !!status.settings.recording;
    $('#paused-banner').hidden = recording;
    const vault = status.vault || {};
    $('#vault-banner').hidden = vault.state !== 'error';
    if (vault.state === 'error') {
      $('#vault-banner-title').textContent = t('Passwords are locked');
      $('#vault-banner-text').textContent = actions.describeVault(vault.error);
    }
    const counts = status.counts || {};
    $('#status-recording').className = `status-item ${recording ? 'ok' : 'warn'}`;
    $('#status-recording').innerHTML = h`<span class="status-dot"></span>${recording ? t('Recording') : t('Paused')}`;
    $('#status-count').textContent = t('{history} in history · {saved} saved · {secrets} passwords', {
      history: I18n.num(counts.all || 0),
      saved: I18n.num(counts.saved || 0),
      secrets: I18n.num(counts.secrets || 0),
    });
    const vaultLabel = vault.state === 'ready' ? t('Vault unlocked') : vault.state === 'error' ? t('Vault unavailable') : t('Vault locked');
    $('#status-vault').innerHTML = h`${icon(vault.state === 'ready' ? 'shield' : 'lock')}${vaultLabel}`;
    $('#app-version').textContent = status.info?.version || '';
  }

  function render() {
    applySettings();
    sidebar.render();
    renderShell();
    timeline.render();
    details.render();
    if (settingsForm.isOpen) settingsForm.render();
  }

  // ------------------------------------------------------------------ wiring
  function wire() {
    $('#search').addEventListener('input', U.debounce((event) => Store.ui({ search: event.target.value, selected: null }), 110));
    $('#search').addEventListener('keydown', (event) => {
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        move(1);
        $('#timeline').focus();
      } else if (event.key === 'Enter') {
        event.preventDefault();
        actions.copy(Store.state.ui.selected || Store.state.list.entries[0]?.id);
      } else if (event.key === 'Escape' && event.target.value) {
        event.stopPropagation();
        actions.search('');
      }
    });
    $('#toggle-sidebar').onclick = () => $('#app').classList.toggle('sidebar-collapsed');
    $('#settings-button').onclick = () => settingsForm.open();
    $('#theme-button').onclick = () => actions.settings({ theme: document.body.dataset.theme === 'dark' ? 'light' : 'dark' });
    $('#new-button').onclick = (event) =>
      Menu.open(event.currentTarget, [
        { icon: 'bookmark', label: t('New snippet'), shortcut: 'Ctrl+N', run: () => actions.create('text') },
        { icon: 'key', label: t('New password'), shortcut: 'Ctrl+Shift+N', run: () => actions.create('secret') },
        { icon: 'card', label: t('New card'), run: () => actions.create('card') },
      ]);
    $('#sort-button').onclick = (event) =>
      Menu.open(
        event.currentTarget,
        Object.entries(SORTS).map(([key, label]) => ({ label: t(label), checked: Store.settings.sort === key, run: () => actions.settings({ sort: key }) }))
      );
    $('#clear-history').onclick = () => actions.clearHistory();
    $('#paused-banner-resume').onclick = () => actions.settings({ recording: true });
    $('#vault-banner-retry').onclick = () => call('vault.open');
    $('#status-vault').onclick = () => settingsForm.open();
    $('#author-link').onclick = (event) => {
      event.preventDefault();
      actions.openUrl(event.currentTarget.href);
    };
    $('#repository-link').onclick = (event) => {
      event.preventDefault();
      actions.openUrl(event.currentTarget.href);
    };
    media.addEventListener('change', () => Store.refresh());
    // A shown password does not stay on screen while the window is hidden.
    document.addEventListener('visibilitychange', () => document.hidden && actions.hideAll());
    document.addEventListener('keydown', keyboard);
  }

  /** Move the selection by ``step`` entries (Infinity: to the last, -Infinity: to the first). */
  function move(step) {
    const entries = Store.state.list.entries;
    if (!entries.length) return;
    const index = entries.findIndex((entry) => entry.id === Store.state.ui.selected);
    const from = index < 0 ? (step > 0 ? -1 : entries.length) : index;
    const next = Math.max(0, Math.min(entries.length - 1, from + step));
    actions.select(entries[next].id, { details: Store.state.ui.drawer != null });
  }

  function keyboard(event) {
    if (document.querySelector('dialog[open]') || Menu.isOpen) return;
    const typing = event.target.closest?.('input, textarea, select, [contenteditable]');
    const ctrl = event.ctrlKey || event.metaKey;
    const views = ['all', 'pinned', 'saved', 'secrets', 'cards'];
    if (ctrl && event.key === ',') return stop(event, () => settingsForm.open());
    if (ctrl && event.code === 'KeyN') return stop(event, () => actions.create(event.shiftKey ? 'secret' : 'text'));
    if (ctrl && event.code === 'KeyF') return stop(event, () => $('#search').select());
    if (ctrl && /^Digit[1-5]$/.test(event.code)) return stop(event, () => actions.view(views[Number(event.code.slice(5)) - 1]));
    if (event.key === 'Escape') {
      header.close();
      if (Store.state.ui.drawer) return stop(event, () => Store.ui({ drawer: null }));
      if (Store.state.ui.search) return stop(event, () => actions.search(''));
      return;
    }
    if (typing) return;
    // Enter and Space belong to the focused button or link (Sort, New, Pin…), not to the list.
    if ((event.key === 'Enter' || event.key === ' ') && event.target.closest?.('button, a, summary, [role="menuitem"]')) return;
    const selected = Store.state.ui.selected;
    const handlers = {
      '/': () => $('#search').select(),
      ArrowDown: () => move(1),
      ArrowUp: () => move(-1),
      PageDown: () => move(8),
      PageUp: () => move(-8),
      Home: () => move(-Infinity),
      End: () => move(Infinity),
      Enter: () => actions.copy(selected),
      ' ': () => selected && Store.ui({ drawer: Store.state.ui.drawer === selected ? null : selected }),
      e: () => selected && actions.edit(selected),
      p: () => selected && actions.pin([selected], !Store.entry(selected)?.pinned),
      Delete: () => selected && actions.remove([selected]),
    };
    const handler = handlers[event.key] || handlers[event.key.toLowerCase?.()];
    if (handler && !ctrl && !event.altKey) stop(event, handler);
  }

  function stop(event, run) {
    event.preventDefault();
    run();
  }

  // ------------------------------------------------------------------ native events
  function closePrompt() {
    const dialog = $('#close-dialog');
    let remember = false;
    Sheet.open(
      dialog,
      h`<form method="dialog">${Sheet.head('info', t('Close Kashkul?'))}
        <div class="sheet-body"><div class="close-options">
          <button type="button" class="close-option" data-choice="background"><span class="tile">${icon('history')}</span>
            <span><strong>${t('Keep running in the background')}</strong><small>${t('Copies are still recorded and the shortcut keeps working.')}</small></span></button>
          <button type="button" class="close-option quit" data-choice="quit"><span class="tile">${icon('close')}</span>
            <span><strong>${t('Quit')}</strong><small>${t('Nothing is recorded until Kashkul starts again.')}</small></span></button>
        </div>
        <label class="toggle-row"><span>${t('Remember my choice')}</span><span class="switch"><input type="checkbox" id="close-remember" /><span></span></span></label></div>
      </form>`
    );
    dialog.querySelector('#close-remember').onchange = (event) => (remember = event.target.checked);
    dialog.querySelectorAll('[data-choice]').forEach((button) => {
      button.onclick = () => {
        dialog.close();
        call('shell.closeChoice', { choice: button.dataset.choice, remember });
      };
    });
  }

  const NOTICES = {
    secret_cleared: () => Toast.show({ tone: 'info', title: t('Clipboard cleared'), body: t('The copied password was removed.'), key: 'secret', timeout: 2600 }),
    vault_error: (notice) => Toast.show({ tone: 'err', title: t('Passwords are locked'), body: actions.describeVault(notice.reason), key: 'vault' }),
    settings_unsaved: (notice) => Toast.show({ tone: 'err', title: t('Settings could not be saved'), body: notice.detail }),
  };

  async function start() {
    const info = await Native.connect();
    Native.on('state', (event) => Store.setStatus(event.state));
    Native.on('notice', (event) => NOTICES[event.notice.code]?.(event.notice));
    Native.on('close-request', closePrompt);
    Native.on('focus', (event) => {
      if (Store.state.ui.view !== 'all') actions.view('all');
      actions.select(event.id, { details: true });
    });
    Native.on('open', (event) => {
      if (event.panel === 'settings') settingsForm.open();
      if (event.panel === 'new') actions.create(event.kind);
    });
    Store.subscribe(render);
    wire();
    const snapshot = await call('state');
    Store.state.ui.view = VIEWS[snapshot.settings.view] ? snapshot.settings.view : 'all';
    Store.setStatus(snapshot);
    $('#app-version').textContent = info.version;
    $('#loading').style.opacity = '0';
    setTimeout(() => $('#loading').remove(), 260);
  }

  window.kashkul = { actions, Store, Overlays, ViewModel };
  start().catch((error) => {
    console.error(error);
    $('#loading').innerHTML = h`<p>${error.message}</p>`;
  });
})();
