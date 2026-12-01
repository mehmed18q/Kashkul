/* The sidebar: views with their counts, the recording switch and the picker shortcut. */
(() => {
  'use strict';
  const { $, $$, on } = U;
  const t = (key, params) => I18n.t(key, params);

  function create({ actions }) {
    on($('#sidebar'), 'click', '[data-view]', (event, button) => actions.view(button.dataset.view));
    $('#record-toggle').onclick = () => actions.settings({ recording: !Store.settings.recording });
    $('#shortcut-card').onclick = () => actions.openPicker();

    function render() {
      const { status, ui } = Store.state;
      const counts = status.counts || {};
      $$('#sidebar [data-view]').forEach((button) => {
        button.setAttribute('aria-current', String(button.dataset.view === ui.view));
        const count = counts[button.dataset.view];
        button.querySelector('.nav-count').textContent = count ? I18n.num(count) : '';
      });
      const recording = !!status.settings.recording;
      const toggle = $('#record-toggle');
      toggle.setAttribute('aria-pressed', String(recording));
      toggle.title = recording ? t('Pause recording') : t('Resume recording');
      $('#record-title').textContent = recording ? t('Recording') : t('Paused');
      $('#record-hint').textContent = recording ? t('Everything you copy is kept') : t('Copies are not being kept');
      toggle.querySelector('use').setAttribute('href', recording ? '#i-pause' : '#i-play');
      const shortcut = status.shortcut || {};
      const label = $('#shortcut-label');
      label.textContent = shortcut.label || '';
      label.hidden = !shortcut.label || shortcut.state === 'off';
    }

    return { render };
  }

  window.Sidebar = { create };
})();
