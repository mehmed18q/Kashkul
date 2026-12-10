/* The list of entries for the current view: grouped under day headings when
 * ordered by date, with copy, pin and more actions on every card. */
(() => {
  'use strict';
  const { h, raw, icon, $, on, highlight } = U;
  const { describe, headline, groupByDay, groupable, VIEWS } = ViewModel;
  const t = (key, params) => I18n.t(key, params);
  const CARD_FIELDS = 12; // a longer card shows the rest in the details drawer

  function create({ actions }) {
    const root = $('#timeline');
    let rendered = '';

    function card(entry, search, dated) {
      const ui = Store.state.ui;
      const info = describe(entry);
      const secret = entry.kind === 'secret';
      const isCard = entry.kind === 'card';
      const titled = !!entry.title || secret || isCard;
      const stamp = dated === 'created' ? entry.created : entry.copied;
      const meta = [
        entry.pinned && !entry.title ? h`<span>${icon('pin')}${t('Pinned')}</span>` : '',
        ...EntryView.facts(entry, { format: !secret }),
      ];
      return h`<article class="entry" data-id="${entry.id}" data-kind="${entry.kind}" data-format="${info.format}"
          tabindex="0" aria-selected="${ui.selected === entry.id}">
        ${EntryView.tile(entry)}
        <div class="entry-body">
          ${titled ? h`<div class="entry-title">${entry.pinned ? icon('pin') : ''}<span dir="auto">${raw(highlight(headline(entry), search))}</span></div>` : ''}
          ${secret
            ? EntryView.secret(entry, ui.revealed.get(entry.id))
            : isCard
              ? EntryView.card(entry, search, { limit: CARD_FIELDS })
              : EntryView.preview(entry, search)}
          ${meta.some(Boolean) ? h`<div class="entry-meta">${meta}</div>` : ''}
        </div>
        <div class="entry-side">
          <time class="entry-time" title="${I18n.dateTime(stamp)}">${dated ? I18n.time(stamp) : I18n.ago(stamp)}</time>
          <div class="entry-actions">
            <button class="icon-button copy-action" data-action="copy" title="${secret ? t('Copy password') : isCard ? t('Copy all') : t('Copy (Enter)')}">${icon('copy')}</button>
            <button class="icon-button" data-action="pin" aria-pressed="${entry.pinned}" title="${entry.pinned ? t('Unpin') : t('Pin')}">${icon('pin')}</button>
            <button class="icon-button" data-action="more" title="${t('More')}" aria-haspopup="menu">${icon('more')}</button>
          </div>
        </div>
      </article>`;
    }

    function empty(view, search) {
      if (search) {
        return h`<div class="empty"><span class="empty-art">${icon('search')}</span>
          <h2>${t('No matches')}</h2><p>${t('Nothing in this view matches “{query}”.', { query: search })}</p>
          <button class="button" data-action="clear-search">${t('Clear search')}</button></div>`;
      }
      const spec = VIEWS[view] || VIEWS.all;
      const [art, title, text] = spec.empty;
      const shortcut = Store.state.status.shortcut?.label;
      // The sentence is translated whole; the key label is set inside it as <kbd>.
      const [before, after] = t('Press {keys} anywhere to open the quick picker.').split('{keys}');
      const hint = view === 'all' && shortcut ? h`<p>${before}<kbd dir="ltr">${shortcut}</kbd>${after}</p>` : '';
      return h`<div class="empty"><span class="empty-art">${icon(art)}</span>
        <h2>${t(title)}</h2>${text ? h`<p>${t(text)}</p>` : ''}${hint}
        ${spec.action ? h`<button class="button primary" data-action="new" data-kind="${spec.action[1]}">${icon('plus')}${t(spec.action[0])}</button>` : ''}</div>`;
    }

    function markup() {
      const { list, ui, status } = Store.state;
      if (!list.loaded) return '';
      const search = ui.search.trim();
      if (!list.entries.length) return empty(ui.view, search);
      const sort = status.settings.sort;
      const field = sort === 'created' ? 'created' : 'copied';
      const groups = groupable(sort) ? groupByDay(list.entries, field) : [{ key: 'all', label: '', entries: list.entries }];
      const remaining = list.total - list.entries.length;
      return h`${groups.map(
        (group) => h`<section class="day">
          ${group.label ? h`<header class="day-head"><strong>${group.label}</strong><span>${group.detail}</span>
            <span class="day-count">${t('{n} items', { n: I18n.num(group.entries.length) })}</span></header>` : ''}
          <div class="entries">${group.entries.map((entry) => card(entry, search, groupable(sort) && field))}</div>
        </section>`
      )}
      ${remaining > 0 ? h`<div class="load-more"><button class="button" data-action="load-more">${t('Show {n} more', { n: I18n.num(Math.min(remaining, Store.PAGE)) })}</button></div>` : ''}`;
    }

    function render() {
      const next = String(markup());
      if (next === rendered) return;
      rendered = next;
      root.innerHTML = next;
    }

    function revealSelected() {
      root.querySelector('.entry[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
    }

    on(root, 'click', '[data-action]', (event, button) => {
      event.stopPropagation();
      const id = button.closest('.entry')?.dataset.id;
      const action = button.dataset.action;
      if (action === 'open-url') event.preventDefault();
      if (id) Store.ui({ selected: id });
      const run = {
        copy: () => actions.copy(id),
        'copy-username': () => actions.copy(id, 'username'),
        'copy-field': () => actions.copyField(id, Number(button.dataset.group), Number(button.dataset.field)),
        details: () => actions.select(id, { details: true }),
        reveal: () => actions.toggleReveal(id),
        pin: () => actions.pin([id], !Store.entry(id)?.pinned),
        // The card re-renders when it becomes selected, so anchor the menu to where
        // the button is now rather than to the element itself.
        more: () => {
          const rect = button.getBoundingClientRect();
          actions.entryMenu(id, { getBoundingClientRect: () => rect });
        },
        'open-url': () => actions.openUrl(button.getAttribute('href')),
        'load-more': () => Store.more(),
        'clear-search': () => actions.search(''),
        new: () => actions.create(button.dataset.kind),
      }[action];
      run?.();
    });
    on(root, 'click', '.entry', (event, article) => {
      if (event.target.closest('[data-action], a')) return; // handled above
      if (getSelection().toString()) return; // the user is selecting text to copy part of it
      actions.select(article.dataset.id, { details: true });
    });
    on(root, 'dblclick', '.entry', (event, article) => {
      if (event.target.closest('[data-action]')) return;
      actions.copy(article.dataset.id);
    });

    /** Briefly highlight a card, to confirm it was copied. */
    function flash(id) {
      const element = root.querySelector(`.entry[data-id="${CSS.escape(id)}"]`);
      if (!element) return;
      element.classList.remove('flash');
      void element.offsetWidth; // restart the animation
      element.classList.add('flash');
    }

    return { render, revealSelected, flash };
  }

  window.Timeline = { create };
})();
