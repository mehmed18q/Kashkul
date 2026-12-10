/* Settings apply immediately and are stored in settings.json. The shortcut is
 * recorded from a key press and registered with the desktop by Kashkul. */
(() => {
  'use strict';
  const { h, icon, $ } = U;
  const t = (key, params) => I18n.t(key, params);
  const PALETTES = ['ocean', 'forest', 'violet', 'rose', 'amber', 'slate'];
  const MODIFIERS = new Set(['Control', 'Shift', 'Alt', 'Meta', 'OS', 'Super', 'Hyper', 'AltGraph']);
  const SHORTCUTS = [
    ['Ctrl+N', 'New snippet'],
    ['Ctrl+Shift+N', 'New password'],
    ['/', 'Search'],
    ['↑ ↓', 'Move through the list'],
    ['Enter', 'Copy the selected entry'],
    ['Space', 'Show details'],
    ['E', 'Edit'],
    ['P', 'Pin or unpin'],
    ['Delete', 'Delete'],
    ['Ctrl+1…5', 'History, Pinned, Saved, Passwords, Cards'],
    ['Ctrl+,', 'Settings'],
    ['Esc', 'Close panels or clear the search'],
  ];

  function create({ actions }) {
    const dialog = $('#settings-dialog');
    let recording = false;

    const segmented = (key, options, value) =>
      h`<div class="segmented" data-setting="${key}">${options.map(([option, label]) => h`<button type="button" data-value="${option}" aria-pressed="${option === value}">${label}</button>`)}</div>`;

    const toggle = (key, title, description, value) =>
      h`<label class="setting"><span class="text"><span>${title}</span><small>${description}</small></span>
        <span class="switch"><input type="checkbox" data-setting="${key}" ${value ? 'checked' : ''} /><span></span></span></label>`;

    const number = (key, title, description, value, min, max) =>
      h`<label class="setting"><span class="text"><span>${title}</span><small>${description}</small></span>
        <input class="input ltr-input" type="number" data-setting="${key}" value="${value}" min="${min}" max="${max}" /></label>`;

    function shortcutStatus(shortcut, settings) {
      if (!settings.hotkeyEnabled) return h`<div class="shortcut-status info">${icon('info')}<span>${t('The shortcut is off. Turn it on to open the quick picker from anywhere.')}</span></div>`;
      if (shortcut.state === 'manual') {
        return h`<div class="shortcut-status info">${icon('info')}<span>${t('Kashkul cannot set shortcuts on this desktop. Bind this command to {keys} in your keyboard settings:', { keys: shortcut.label })}</span></div>
          <div class="command-line"><code>${shortcut.command}</code><button type="button" class="icon-button small" data-shell="copy-command" title="${t('Copy')}">${icon('copy')}</button></div>`;
      }
      if (shortcut.state === 'error') return h`<div class="shortcut-status err">${icon('alert')}<span>${t('The shortcut could not be registered: {detail}', { detail: shortcut.detail })}</span></div>`;
      const separator = I18n.language === 'fa' ? '، ' : ', ';
      const warnings = [];
      if (shortcut.conflicts?.length) {
        warnings.push(t('Also used by: {names}. The desktop may run only one of them; choose other keys.', { names: shortcut.conflicts.join(separator) }));
      }
      if (shortcut.habits?.length) {
        warnings.push(t('Applications use {keys} for: {uses}. While Kashkul holds it, it stops working there; choose other keys.', { keys: shortcut.label, uses: shortcut.habits.map((use) => t(use)).join(separator) }));
      }
      if (warnings.length) return h`${warnings.map((text) => h`<div class="shortcut-status warn">${icon('alert')}<span>${text}</span></div>`)}`;
      return h`<div class="shortcut-status ok">${icon('check')}<span>${t('Registered with GNOME: it works in every application.')}</span></div>`;
    }

    function vaultStatus(vault) {
      const states = {
        ready: [vault.provider === 'file' ? 'warn' : 'ok', vault.provider === 'file' ? t('Unlocked · key file in your data folder') : t('Unlocked · key in the system keyring')],
        opening: ['info', t('Opening the keyring…')],
        error: ['err', actions.describeVault(vault.error)],
        closed: ['info', t('Locked until a password is used')],
      };
      const [tone, text] = states[vault.state] || states.closed;
      return h`<div class="shortcut-status ${tone}">${icon(tone === 'ok' ? 'shield' : tone === 'info' ? 'lock' : 'alert')}<span>${text}</span></div>`;
    }

    function body(s) {
      const status = Store.state.status;
      const shortcut = status.shortcut || {};
      return h`
        <section class="settings-section"><h3>${t('Quick picker')}</h3>
          <div class="shortcut-box">
            <div class="shortcut-row">
              <button type="button" class="recorder ${recording ? 'recording' : ''}" id="recorder" title="${t('Click, then press the new keys')}">
                ${recording ? t('Press the keys…') : h`<kbd>${shortcut.label || s.hotkey}</kbd>`}</button>
              <span class="text muted">${recording ? t('Esc cancels') : t('Click to record a new shortcut')}</span>
              <span class="spacer" style="flex:1"></span>
              <span class="switch" title="${t('Global shortcut')}"><input type="checkbox" data-setting="hotkeyEnabled" ${s.hotkeyEnabled ? 'checked' : ''} /><span></span></span>
            </div>
            ${shortcutStatus(shortcut, s)}
          </div>
          ${toggle('pickerReady', t('Keep the quick picker ready'), t('It opens instantly, at the cost of some memory while idle.'), s.pickerReady)}
        </section>
        <section class="settings-section"><h3>${t('History')}</h3>
          ${toggle('recording', t('Record what I copy'), t('Text and images you copy or cut anywhere are kept, with the time.'), s.recording)}
          ${toggle('captureImages', t('Keep images'), t('Screenshots and copied pictures.'), s.captureImages)}
          ${toggle('ignoreSensitive', t('Skip passwords from password managers'), t('Copies marked as secret (KeePassXC, Bitwarden…) are never kept.'), s.ignoreSensitive)}
          ${number('historyLimit', t('Keep at most'), t('Entries in the history; 0 keeps everything. Pinned, saved and titled entries do not count.'), s.historyLimit, 0, 100000)}
          ${number('historyDays', t('Forget after (days)'), t('0 never forgets.'), s.historyDays, 0, 3650)}
          ${number('maxTextKB', t('Largest text kept (KB)'), t('Longer copies are skipped.'), s.maxTextKB, 1, 16384)}
          ${number('maxImageMB', t('Largest image kept (MB)'), t('Bigger images are skipped.'), s.maxImageMB, 1, 256)}
          <div class="setting"><span class="text"><span>${t('Clear history')}</span><small>${t('Deletes everything that is not pinned, saved or titled.')}</small></span>
            <button type="button" class="button danger" data-shell="clear">${icon('eraser')}${t('Clear…')}</button></div>
        </section>
        <section class="settings-section"><h3>${t('Passwords')}</h3>
          ${vaultStatus(status.vault || {})}
          ${number('clearSecretAfter', t('Clear the clipboard after (seconds)'), t('After you copy a password, it is removed from the clipboard; 0 leaves it there.'), s.clearSecretAfter, 0, 3600)}
          ${number('hideSecretAfter', t('Hide a shown password after (seconds)'), t('0 keeps it visible until you hide it.'), s.hideSecretAfter, 0, 3600)}
        </section>
        <section class="settings-section"><h3>${t('Appearance')}</h3>
          <div class="setting"><span class="text"><span>${t('Theme')}</span></span>
            ${segmented('theme', [['auto', t('System')], ['light', t('Light')], ['dark', t('Dark')]], s.theme)}</div>
          <div class="setting"><span class="text"><span>${t('Language')}</span></span>${segmented('language', Header.LANGUAGES, s.language)}</div>
          <div class="setting"><span class="text"><span>${t('Density')}</span></span>
            ${segmented('density', [['comfortable', t('Comfortable')], ['compact', t('Compact')]], s.density)}</div>
          <div class="palette-grid">${PALETTES.map((p) => h`<button type="button" class="palette-choice" data-palette="${p}" data-setting-palette="${p}" aria-pressed="${p === s.palette}"><span class="palette-swatch"></span>${t(p)}</button>`)}</div>
        </section>
        <section class="settings-section"><h3>${t('Behavior')}</h3>
          ${toggle('autostart', t('Start when I log in'), t('Kashkul starts in the background, so nothing you copy is missed.'), s.autostart)}
          <div class="setting"><span class="text"><span>${t('When the window is closed')}</span><small>${t('In the background, recording continues.')}</small></span>
            ${segmented('closeAction', [['ask', t('Ask')], ['background', t('Keep running')], ['quit', t('Quit')]], s.closeAction)}</div>
          ${toggle('confirmDelete', t('Confirm before deleting'), t('Deleting can always be undone for a minute.'), s.confirmDelete)}
        </section>
        <section class="settings-section"><h3>${t('Storage')}</h3>
          <div class="setting"><span class="text"><span class="path-text">${status.paths?.data || ''}</span>
            <small>${t('The history database. Passwords in it are encrypted.')}</small></span>
            <span class="toolbar-group"><button type="button" class="button" data-shell="folder-data">${icon('folder')}${t('Open folder')}</button></span></div>
          <div class="setting"><span class="text"><span class="path-text">${status.paths?.config || ''}</span>
            <small>${t('Settings (settings.json) and logs.')}</small></span>
            <button type="button" class="icon-button" data-shell="folder-config" title="${t('Open folder')}">${icon('folder')}</button></div>
        </section>
        <section class="settings-section"><h3>${t('Keyboard shortcuts')}</h3>
          <div class="shortcuts">${SHORTCUTS.map(([keys, label]) => h`<kbd>${keys}</kbd><span>${t(label)}</span>`)}</div>
        </section>
        <section class="settings-section"><h3>${t('About')}</h3>
          <div class="setting about"><img class="about-logo" src="icon.svg" alt="" /><span class="text"><span><strong>${t('Kashkul')}</strong> <span dir="ltr">${status.info?.version || ''}</span></span>
            <small>${t('Development by')} <span translate="no">${status.info?.author || ''}</span> · ${t('Copy. Keep. Find.')}</small></span>
            <button type="button" class="button" data-shell="github">${icon('github')}GitHub</button></div>
        </section>`;
    }

    function render() {
      const container = dialog.querySelector('.sheet-body');
      if (!container || !dialog.open) return;
      const scroll = container.scrollTop;
      const focused = document.activeElement?.dataset?.setting;
      container.innerHTML = h`${body(Store.settings)}`;
      container.scrollTop = scroll;
      if (focused) container.querySelector(`input[data-setting="${focused}"]`)?.focus();
      if (recording) $('#recorder')?.focus();
    }

    function stopRecording() {
      recording = false;
      render();
    }

    async function recordKey(event) {
      if (!recording) return;
      event.preventDefault();
      event.stopPropagation();
      if (event.key === 'Escape') return stopRecording();
      if (MODIFIERS.has(event.key)) return;
      const result = await Native.call('shortcut.record', {
        code: event.code,
        ctrl: event.ctrlKey,
        shift: event.shiftKey,
        alt: event.altKey,
        super: event.metaKey,
      });
      if (!result.ok) {
        Overlays.Toast.show({ tone: 'warn', title: t('Use Ctrl, Alt or Super with a key'), body: t('For example Ctrl+Alt+V or Super+Shift+V.'), key: 'shortcut' });
        return;
      }
      stopRecording();
    }

    function open() {
      recording = false;
      Overlays.Sheet.open(
        dialog,
        h`<form method="dialog">${Overlays.Sheet.head('settings', t('Settings'), t('Changes are saved right away'))}
          <div class="sheet-body"></div>
          <footer class="sheet-foot"><span class="spacer"></span><button class="button primary" data-dismiss>${t('Done')}</button></footer></form>`,
        { onClose: () => (recording = false) }
      );
      render();
      const container = dialog.querySelector('.sheet-body');
      container.addEventListener('click', (event) => {
        if (event.target.closest('#recorder')) {
          recording = !recording;
          render();
          return;
        }
        const choice = event.target.closest('[data-value]');
        const group = choice?.closest('[data-setting]');
        if (group) actions.settings({ [group.dataset.setting]: choice.dataset.value });
        const palette = event.target.closest('[data-setting-palette]');
        if (palette) actions.settings({ palette: palette.dataset.settingPalette });
        const shell = event.target.closest('[data-shell]')?.dataset.shell;
        if (shell === 'folder-data') Native.call('shell.openFolder', { which: 'data' });
        if (shell === 'folder-config') Native.call('shell.openFolder', { which: 'config' });
        if (shell === 'github') actions.openUrl(Store.state.status.info.repository);
        if (shell === 'copy-command') actions.copyText(Store.state.status.shortcut.command);
        if (shell === 'clear') actions.clearHistory();
      });
      container.addEventListener('change', (event) => {
        const key = event.target.dataset.setting;
        if (!key) return;
        const target = event.target;
        const value = target.type === 'checkbox' ? target.checked : target.type === 'number' ? Math.round(Number(target.value)) : target.value.trim();
        actions.settings({ [key]: value });
      });
    }

    dialog.addEventListener('keydown', recordKey, true);

    return {
      open,
      render,
      get isOpen() {
        return dialog.open;
      },
    };
  }

  window.SettingsForm = { create };
})();
