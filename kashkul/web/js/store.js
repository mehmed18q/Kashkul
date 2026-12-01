/* The interface state and its observers.
 *
 * ``status`` mirrors the Application's snapshot (settings, counts, vault…) and is
 * replaced on every push. ``list`` is the current page of entries for the view,
 * search and sort in ``ui``; it is reloaded when the snapshot's revision says
 * entries changed. Notifications are batched per task so a burst renders once,
 * and nothing renders while the window is hidden (a hidden page draws no frames,
 * so replaced markup would pile up); the latest state renders when it is shown. */
(() => {
  'use strict';
  const PAGE = 150;
  const listeners = new Set();
  let queued = false;
  let stale = false;
  let request = 0;
  let wanted = { key: '', revision: -2 }; // the query asked for last (answered or not)

  const state = {
    status: { settings: {}, counts: {}, vault: {}, shortcut: {}, info: {}, revision: -1 },
    list: { entries: [], total: 0, loaded: false, limit: PAGE, revision: -1, key: '' },
    ui: { view: 'all', search: '', selected: null, drawer: null, revealed: new Map() },
  };

  function notify() {
    if (document.hidden) {
      stale = true;
      return;
    }
    if (queued) return;
    queued = true;
    queueMicrotask(() => {
      queued = false;
      for (const listener of listeners) listener(state);
    });
  }

  document.addEventListener('visibilitychange', () => {
    if (document.hidden || !stale) return;
    stale = false;
    notify();
  });

  const queryKey = () => JSON.stringify([state.ui.view, state.ui.search.trim(), state.status.settings.sort]);

  /** Fetch the current page unless that exact query is already answered or on its
   * way; answers to anything but the newest request are dropped. */
  async function load(force = false) {
    const key = queryKey();
    const revision = state.status.revision;
    if (!force && wanted.key === key && wanted.revision === revision) return;
    if (wanted.key !== key) state.list.limit = PAGE;
    wanted = { key, revision };
    const mine = ++request;
    const result = await Native.call('entries.query', {
      view: state.ui.view,
      search: state.ui.search.trim(),
      sort: state.status.settings.sort,
      limit: state.list.limit,
    });
    if (mine !== request || !result?.ok) return;
    Object.assign(state.list, { entries: result.entries, total: result.total, loaded: true, revision, key });
    const ids = new Set(result.entries.map((entry) => entry.id));
    if (state.ui.selected && !ids.has(state.ui.selected)) state.ui.selected = result.entries[0]?.id ?? null;
    notify();
  }

  window.Store = {
    state,
    PAGE,
    subscribe(listener) {
      listeners.add(listener);
    },
    setStatus(snapshot) {
      state.status = snapshot;
      notify();
      load();
    },
    ui(patch) {
      Object.assign(state.ui, patch);
      notify();
      load();
    },
    more() {
      state.list.limit += PAGE;
      load(true);
    },
    reload: () => load(true),
    refresh: notify,
    entry: (id) => state.list.entries.find((entry) => entry.id === id),
    get settings() {
      return state.status.settings;
    },
  };
})();
