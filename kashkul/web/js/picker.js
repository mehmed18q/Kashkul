/* The quick picker: search, choose, copy, close. Everything is reachable from the
 * keyboard; the window closes itself after a copy so the user can paste at once. */
(() => {
  'use strict';
  const { h, raw, icon, $, $$, on, highlight, debounce } = U;
  const { describe, headline } = ViewModel;
  const { pinnedFirst, fieldRows, move, nextTab, command, PAGE } = PickerModel;
  const t = (key, params) => I18n.t(key, params);
  const call = (method, params) => Native.call(method, params);
  const media = matchMedia('(prefers-color-scheme: dark)');

  const state = {
    status: { settings: {}, counts: {} },
    view: 'all',
    search: '',
    entries: [],
    selected: null,
    revealed: new Map(), // id → password, while shown
    request: 0,
  };

  // ------------------------------------------------------------------ data

  async function load() {
    const mine = ++state.request;
    const query = (view, limit = PAGE) => call('entries.query', { view, search: state.search.trim(), sort: 'recent', limit });
    let entries;
    if (state.view === 'all') {
      const [pinned, recent] = await Promise.all([query('pinned', 40), query('all')]);
      entries = pinnedFirst(pinned.entries || [], recent.entries || []);
    } else if (state.view === 'cards') {
      entries = fieldRows((await query('cards')).entries || [], state.search.trim());
    } else {
      entries = (await query(state.view)).entries || [];
    }
    if (mine !== state.request) return; // a newer search or tab answered first
    state.entries = entries;
    if (!entries.some((entry) => entry.id === state.selected)) state.selected = entries[0]?.id ?? null;
    render();
  }

  const loadSoon = debounce(load, 60);

  // ------------------------------------------------------------------ rendering

  function applySettings() {
    const settings = state.status.settings;
    const dark = settings.theme === 'dark' || (settings.theme === 'auto' && media.matches);
    document.body.dataset.theme = dark ? 'dark' : 'light';
    document.body.dataset.palette = settings.palette || 'ocean';
    if (I18n.language !== settings.language) I18n.setLanguage(settings.language);
  }

  /** A value of a card, in the Cards tab: its name, where it is from, and the value itself. */
  function fieldRow(row, index) {
    const from = [row.heading, row.card.title].filter(Boolean).join(' · ');
    return h`<li class="picker-row" role="option" data-id="${row.id}" aria-selected="${row.id === state.selected}">
      <span class="row-key" dir="ltr">${index < 9 ? I18n.num(index + 1) : ''}</span>
      ${EntryView.tile(row.card, 'small')}
      <span class="row-text">
        <strong dir="auto">${raw(highlight(row.name || row.value, state.search))}</strong>
        <small dir="auto">${row.card.pinned ? icon('pin') : ''}${raw(highlight(from, state.search))}</small>
      </span>
      ${row.name ? h`<span class="row-value"><bdi>${raw(highlight(row.value, state.search))}</bdi></span>` : ''}
    </li>`;
  }

  function row(entry, index) {
    if (entry.kind === 'field') return fieldRow(entry, index);
    const info = describe(entry);
    const secret = entry.kind === 'secret';
    const revealed = state.revealed.get(entry.id);
    let sub = '';
    if (secret) sub = entry.username || entry.url || t('Password');
    else if (entry.title) sub = (entry.preview || '').split('\n')[0];
    else if (entry.kind === 'image') sub = I18n.size(entry.size);
    else if (entry.kind === 'card') sub = EntryView.sizeFact(entry);
    else sub = t(info.label) + (entry.lines > 1 ? ` · ${t('{n} lines', { n: I18n.num(entry.lines) })}` : '');
    const main = secret && revealed != null ? revealed : headline(entry);
    return h`<li class="picker-row" role="option" data-id="${entry.id}" aria-selected="${entry.id === state.selected}">
      <span class="row-key" dir="ltr">${index < 9 ? I18n.num(index + 1) : ''}</span>
      ${entry.kind === 'image' && entry.thumbnail ? h`<img class="row-thumb" src="${entry.thumbnail}" alt="" />` : EntryView.tile(entry, 'small')}
      <span class="row-text">
        <strong class="${info.mono && !entry.title ? 'mono' : ''} ${secret && revealed != null ? 'mono revealed' : ''}" dir="auto">${raw(highlight(main, state.search))}</strong>
        <small dir="auto">${entry.pinned ? icon('pin') : ''}${raw(highlight(sub, state.search))}</small>
      </span>
      ${secret ? h`<button class="icon-button small" data-action="reveal" aria-pressed="${revealed != null}" title="${revealed != null ? t('Hide password') : t('Show password')} (Ctrl+E)">${icon(revealed != null ? 'eye-off' : 'eye')}</button>` : ''}
      <time>${I18n.ago(entry.copied)}</time>
    </li>`;
  }

  function preview() {
    const entry = state.entries.find((item) => item.id === state.selected);
    if (!entry) return '';
    if (entry.kind === 'secret') {
      const user = entry.username ? h`<span>${icon('user')}<b dir="ltr">${entry.username}</b></span>` : '';
      const url = entry.url ? h`<span>${icon('link')}<b dir="ltr">${entry.url}</b></span>` : '';
      return h`<div class="preview-facts">${user}${url}<span>${icon('lock')}${t('Hidden everywhere until you press the eye')}</span></div>`;
    }
    if (entry.kind === 'image') return h`<img class="preview-image" src="${entry.thumbnail}" alt="${t('Copied image')}" />`;
    if (entry.kind === 'field') {
      const heading = entry.heading ? h`<span>${icon('folder')}<bdi>${entry.heading}</bdi></span>` : '';
      return h`<pre class="preview-text">${entry.value}</pre>
        <div class="preview-facts"><span>${icon('card')}<bdi>${entry.card.title}</bdi></span>${heading}</div>`;
    }
    if (entry.kind === 'card') {
      const fields = (entry.groups || []).flatMap((group) => group.fields);
      return h`<dl class="preview-card">${fields.map((field) => h`<dt><bdi>${field.name}</bdi></dt><dd><bdi>${field.value}</bdi></dd>`)}</dl>`;
    }
    const info = describe(entry);
    return h`<pre class="preview-text ${info.mono ? 'mono' : ''}">${entry.preview}${entry.shortened ? '…' : ''}</pre>
      <div class="preview-facts">${EntryView.facts(entry)}<span>${I18n.dateTime(entry.copied)}</span></div>`;
  }

  function hints() {
    const selected = state.entries.find((entry) => entry.id === state.selected);
    const items =
      selected?.kind === 'secret'
        ? [['↵', t('copy & close')], ['⇧↵', t('copy username')], ['Ctrl+E', t('show or hide')], ['Tab', t('switch')], ['Esc', t('close')]]
        : [['↵', t('copy & close')], ['↑↓', t('move')], ['Tab', t('switch')], ['Alt+1…9', t('quick copy')], ['Esc', t('close')]];
    return h`${items.map(([keys, label]) => h`<span><kbd dir="ltr">${keys}</kbd>${label}</span>`)}`;
  }

  function empty() {
    const searching = !!state.search.trim();
    return h`<li class="picker-empty">${icon(searching ? 'search' : 'kashkul')}<strong>${searching ? t('Nothing matches') : t('Nothing here yet')}</strong></li>`;
  }

  function render() {
    applySettings();
    $$('#tabs [data-view]').forEach((tab) => {
      tab.setAttribute('aria-selected', String(tab.dataset.view === state.view));
      const count = tab.querySelector('.tab-count');
      if (count) count.textContent = state.status.counts?.[tab.dataset.view] ? I18n.num(state.status.counts[tab.dataset.view]) : '';
    });
    $('#list').innerHTML = state.entries.length ? h`${state.entries.map(row)}` : empty();
    $('#preview').innerHTML = preview();
    $('#preview').hidden = !state.selected;
    $('#hints').innerHTML = hints();
    $('#list .picker-row[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
  }

  // ------------------------------------------------------------------ commands

  async function copy(id, part) {
    if (!id) return;
    const item = state.entries.find((entry) => entry.id === id);
    const request = item?.kind === 'field' ? { id: item.card.id, part: 'field', group: item.group, field: item.field } : { id, part };
    const result = await call('entry.copy', request);
    if (result.ok) dismiss();
  }

  async function toggleReveal(id) {
    const entry = state.entries.find((item) => item.id === id);
    if (entry?.kind !== 'secret') return;
    if (state.revealed.has(id)) {
      state.revealed.delete(id);
    } else {
      const result = await call('secret.reveal', { id });
      if (!result.ok) return;
      state.revealed.set(id, result.value);
    }
    render();
  }

  function dismiss() {
    state.revealed.clear();
    $('#list').innerHTML = '';
    call('picker.dismiss');
  }

  function setView(view) {
    state.view = view;
    state.selected = null;
    load();
  }

  const COMMANDS = {
    move: ({ step }) => {
      state.selected = move(state.entries, state.selected, step);
      render();
    },
    'tab-step': ({ step }) => setView(nextTab(state.view, step)),
    tab: ({ view }) => setView(view),
    copy: () => copy(state.selected),
    'copy-username': () => {
      const entry = state.entries.find((item) => item.id === state.selected);
      copy(state.selected, entry?.kind === 'secret' && entry.username ? 'username' : undefined);
    },
    'copy-index': ({ index }) => copy(state.entries[index]?.id),
    reveal: () => toggleReveal(state.selected),
    pin: async () => {
      const selected = state.entries.find((item) => item.id === state.selected);
      const entry = selected?.kind === 'field' ? selected.card : selected; // a value pins its card
      if (entry) await call('entry.pin', { ids: [entry.id], pinned: !entry.pinned });
      load();
    },
    'open-main': () => {
      call('window.show');
      dismiss();
    },
    escape: () => {
      if (state.search) {
        $('#query').value = '';
        state.search = '';
        load();
      } else dismiss();
    },
  };

  // ------------------------------------------------------------------ wiring

  function present(status) {
    if (status) state.status = status;
    state.view = 'all';
    state.search = '';
    state.selected = null;
    state.revealed.clear();
    $('#query').value = '';
    applySettings();
    load();
    $('#query').focus();
  }

  function wire() {
    $('#query').addEventListener('input', (event) => {
      state.search = event.target.value;
      state.selected = null;
      loadSoon();
    });
    document.addEventListener('keydown', (event) => {
      const action = command(event);
      if (!action) return;
      event.preventDefault();
      COMMANDS[action.name]?.(action);
    });
    on($('#tabs'), 'click', '[data-view]', (event, tab) => setView(tab.dataset.view));
    on($('#list'), 'click', '.picker-row', (event, item) => {
      if (event.target.closest('[data-action="reveal"]')) return toggleReveal(item.dataset.id);
      copy(item.dataset.id);
    });
    on($('#list'), 'mousemove', '.picker-row', (event, item) => {
      if (state.selected === item.dataset.id) return;
      state.selected = item.dataset.id;
      $$('#list .picker-row').forEach((element) => element.setAttribute('aria-selected', String(element === item)));
      $('#preview').innerHTML = preview();
      $('#hints').innerHTML = hints();
    });
    $('#open-main').onclick = () => COMMANDS['open-main']();
    media.addEventListener('change', applySettings);
  }

  async function start() {
    await Native.connect();
    Native.on('present', (event) => present(event.state));
    Native.on('state', (event) => {
      state.status = event.state;
      load();
    });
    Native.on('dismiss', dismiss);
    wire();
    // Load while hidden, so the first frame after "present" already shows the list.
    state.status = await call('state');
    applySettings();
    I18n.apply();
    await load();
  }

  window.kashkulPicker = { state, present, COMMANDS };
  start().catch((error) => console.error(error));
})();
