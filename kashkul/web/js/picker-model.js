/* The quick picker's logic without the DOM: which entries a tab lists, how keys
 * map to commands and how the selection moves. Tested in Node. */
(() => {
  'use strict';
  const TABS = ['all', 'pinned', 'saved', 'secrets', 'cards'];
  const PAGE = 120;
  const MAX_FIELD_ROWS = 400;

  /** Pinned entries first, then the rest in their own order, without duplicates. */
  function pinnedFirst(pinned, recent, limit = PAGE) {
    const seen = new Set(pinned.map((entry) => entry.id));
    return [...pinned, ...recent.filter((entry) => !seen.has(entry.id))].slice(0, limit);
  }

  /** The Cards tab lists values rather than cards: one row per field that has a
   * value. With a search, a card shows the fields that match it, or all of them
   * when the card matched elsewhere (its title, its note, a Persian letter variant). */
  function fieldRows(cards, search = '') {
    const terms = search.toLowerCase().split(/\s+/).filter(Boolean);
    const rows = cards.flatMap((card) => {
      const fields = (card.groups || []).flatMap((group, g) =>
        group.fields.map((field, f) => ({
          id: `${card.id}:${g}:${f}`,
          kind: 'field',
          card,
          group: g,
          field: f,
          heading: group.title,
          name: field.name,
          value: field.value,
        }))
      );
      const text = (row) => `${card.title} ${row.heading} ${row.name} ${row.value}`.toLowerCase();
      const matching = fields.filter((row) => terms.every((term) => text(row).includes(term)));
      return (matching.length ? matching : fields).filter((row) => row.value);
    });
    return rows.slice(0, MAX_FIELD_ROWS);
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

  window.PickerModel = { TABS, PAGE, pinnedFirst, fieldRows, move, nextTab, command };
})();
