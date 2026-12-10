/* The details drawer: the whole content of one entry (every field of a card), its note and facts. */
(() => {
  'use strict';
  const { h, icon, $, on } = U;
  const { describe, headline, cssColor } = ViewModel;
  const t = (key, params) => I18n.t(key, params);

  function create({ actions }) {
    const drawer = $('#drawer');
    let current = null; // the full entry shown
    let revision = -1;
    let rendered = '';

    async function fetch(id) {
      const result = await Native.call('entry.get', { id });
      if (Store.state.ui.drawer !== id) return; // closed or switched meanwhile
      current = result.ok ? result.entry : null;
      revision = Store.state.status.revision;
      if (!current) Store.ui({ drawer: null });
      render();
    }

    function content(entry) {
      const info = describe(entry);
      if (entry.kind === 'image') return h`<img class="content-image" src="${entry.image}" alt="${t('Copied image')}" />`;
      if (entry.kind === 'secret') return EntryView.secret(entry, Store.state.ui.revealed.get(entry.id));
      if (entry.kind === 'card') return EntryView.card(entry);
      const swatch = entry.format === 'color' ? cssColor(entry.text) : '';
      return h`${swatch ? h`<div class="color-preview" style="--swatch:${swatch}"></div>` : ''}
        <pre class="content-box ${info.mono ? 'mono' : ''}">${entry.text}</pre>`;
    }

    function facts(entry) {
      const info = describe(entry);
      const rows = [
        [t('Type'), t(info.label) + (entry.formatLocked ? ` · ${t('chosen by you')}` : '')],
        [entry.origin === 'manual' ? t('Added') : t('First copied'), I18n.dateTime(entry.created)],
      ];
      if (entry.copies) rows.push([t('Last copied'), I18n.dateTime(entry.copied)], [t('Times copied'), I18n.num(entry.copies)]);
      const size = EntryView.sizeFact(entry);
      if (entry.kind === 'card') rows.push([t('Fields'), I18n.num(entry.fields || 0)]);
      else if (size) rows.push([t('Size'), size]);
      if (entry.kind === 'text' && entry.lines > 1) rows.push([t('Characters'), I18n.num(entry.length)]);
      return h`<dl class="facts">${rows.map(([term, value]) => h`<dt>${term}</dt><dd>${value}</dd>`)}</dl>`;
    }

    function markup(entry) {
      const info = describe(entry);
      const subtitle = [t(info.label), entry.pinned ? t('Pinned') : '', entry.saved ? t('Saved') : ''].filter(Boolean).join(' · ');
      const link = entry.format === 'link' ? entry.text.trim() : entry.kind === 'secret' ? entry.url : '';
      const copyLabel = { secret: t('Copy password'), card: t('Copy all') }[entry.kind] || t('Copy');
      const contentLabel = { secret: t('Password'), card: t('Fields') }[entry.kind] || t('Content');
      return h`<header class="drawer-head">
          ${EntryView.tile(entry.kind === 'text' ? { ...entry, preview: entry.text } : entry)}
          <div class="title"><h2 dir="auto">${headline(entry.kind === 'text' ? { ...entry, preview: entry.text } : entry)}</h2><p>${subtitle}</p></div>
          <button class="icon-button" data-action="close" title="${t('Close (Esc)')}">${icon('close')}</button>
        </header>
        <div class="drawer-actions">
          <button class="button primary" data-action="copy">${icon('copy')}${copyLabel}</button>
          <button class="button" data-action="edit">${icon('edit')}${t('Edit')}</button>
          <button class="button" data-action="pin">${icon(entry.pinned ? 'pin-off' : 'pin')}${entry.pinned ? t('Unpin') : t('Pin')}</button>
          ${link ? h`<button class="icon-button" data-action="open" title="${t('Open in browser')}">${icon('external')}</button>` : ''}
          <button class="icon-button danger" data-action="delete" title="${t('Delete')}">${icon('trash')}</button>
        </div>
        <div class="drawer-body">
          <section class="drawer-section"><h3>${contentLabel}</h3>${content(entry)}</section>
          ${entry.note ? h`<section class="drawer-section"><h3>${t('Note')}</h3><p class="note-box">${entry.note}</p></section>` : ''}
          <section class="drawer-section"><h3>${t('Details')}</h3>${facts(entry)}</section>
        </div>`;
    }

    function render() {
      const id = Store.state.ui.drawer;
      drawer.hidden = !id;
      if (!id) {
        current = null;
        rendered = '';
        return;
      }
      if (!current || current.id !== id || revision !== Store.state.status.revision) {
        if (current?.id !== id) drawer.innerHTML = '';
        fetch(id);
        return;
      }
      const next = String(markup(current));
      if (next !== rendered) {
        rendered = next;
        drawer.innerHTML = next;
      }
    }

    on(drawer, 'click', '[data-action]', (event, button) => {
      if (!current) return;
      const id = current.id;
      const run = {
        close: () => Store.ui({ drawer: null }),
        copy: () => actions.copy(id),
        'copy-username': () => actions.copy(id, 'username'),
        'copy-field': () => actions.copyField(id, Number(button.dataset.group), Number(button.dataset.field)),
        reveal: () => actions.toggleReveal(id),
        edit: () => actions.edit(id),
        pin: () => actions.pin([id], !current.pinned),
        delete: () => actions.remove([id]),
        open: () => actions.openUrl(current.kind === 'secret' ? current.url : current.text.trim()),
        'open-url': () => actions.openUrl(button.getAttribute('href')),
      }[button.dataset.action];
      if (button.dataset.action === 'open-url') event.preventDefault();
      run?.();
    });

    return {
      render,
      get isOpen() {
        return !drawer.hidden;
      },
    };
  }

  window.Details = { create };
})();
