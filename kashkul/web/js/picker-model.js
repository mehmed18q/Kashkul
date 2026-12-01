/* The quick picker's logic without the DOM: which entries a tab lists, how keys
 * map to commands and how the selection moves. Tested in Node. */
(() => {
  'use strict';
  const TABS = ['all', 'pinned', 'saved', 'secrets'];
  const PAGE = 120;

  /** Pinned entries first, then the rest in their own order, without duplicates. */
  function pinnedFirst(pinned, recent, limit = PAGE) {
    const seen = new Set(pinned.map((entry) => entry.id));
    return [...pinned, ...recent.filter((entry) => !seen.has(entry.id))].slice(0, limit);
  }

  /** The id ``step`` places away from ``selected`` (clamped), or the first one. */
  function move(entries, selected, step) {
    if (!entries.length) return null;
    const index = entries.findIndex((entry) => entry.id === selected);
    if (index < 0) return entries[0].id;
    return entries[Math.max(0, Math.min(entries.length - 1, index + step))].id;
  }

  function nextTab(current, step) {
    const index = TABS.indexOf(current);
    return TABS[(Math.max(0, index) + step + TABS.length) % TABS.length];
  }

  /** The command for a key press, or null to let the search field have it. */
  function command(event) {
    const ctrl = event.ctrlKey || event.metaKey;
    const digit = /^Digit([1-9])$/.exec(event.code || '');
    if (event.altKey && digit) return { name: 'copy-index', index: Number(digit[1]) - 1 };
    if (ctrl && digit && Number(digit[1]) <= TABS.length) return { name: 'tab', view: TABS[Number(digit[1]) - 1] };
    if (ctrl && event.code === 'KeyE') return { name: 'reveal' };
    if (ctrl && event.code === 'KeyP') return { name: 'pin' };
    if (ctrl && event.code === 'KeyO') return { name: 'open-main' };
    const keys = {
      ArrowDown: { name: 'move', step: 1 },
      ArrowUp: { name: 'move', step: -1 },
      PageDown: { name: 'move', step: 6 },
      PageUp: { name: 'move', step: -6 },
      Tab: { name: 'tab-step', step: event.shiftKey ? -1 : 1 },
      Enter: { name: event.shiftKey ? 'copy-username' : 'copy' },
      Escape: { name: 'escape' },
    };
    return keys[event.key] || null;
  }

  window.PickerModel = { TABS, PAGE, pinnedFirst, move, nextTab, command };
})();
