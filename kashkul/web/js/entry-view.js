/* Markup for the pieces of an entry: its icon tile, content preview, facts and
 * the masked password field. Used by the timeline, the details drawer and the
 * quick picker, so an entry looks the same everywhere. */
(() => {
  'use strict';
  const { h, raw, icon, highlight } = U;
  const { describe, cssColor } = ViewModel;
  const t = (key, params) => I18n.t(key, params);
  const MASK = '••••••••••';

  function tile(entry, extra = '') {
    const info = describe(entry);
    const swatch = entry.format === 'color' ? cssColor(entry.preview) : '';
    if (swatch) return h`<span class="tile swatch ${extra}" style="--swatch:${swatch}" aria-hidden="true"></span>`;
    return h`<span class="tile ${extra}" data-kind="${entry.kind}" data-format="${info.format}" aria-hidden="true">${icon(info.icon)}</span>`;
  }

  /** The preview of text, a thumbnail of an image; nothing for passwords. */
  function preview(entry, search = '', { titled = !!entry.title } = {}) {
    if (entry.kind === 'image') {
      return entry.thumbnail ? h`<img class="entry-thumb" src="${entry.thumbnail}" alt="${t('Copied image')}" loading="lazy" />` : '';
    }
    if (entry.kind !== 'text') return '';
    const info = describe(entry);
    const text = entry.preview + (entry.shortened ? '…' : '');
    if (titled && !text.trim()) return '';
    const marked = raw(highlight(text, search));
    // Code sits in a padded box; the line clamp goes on the text inside it, so a
    // clipped line never shows through the padding.
    if (info.mono) return h`<div class="entry-code"><p class="entry-preview mono">${marked}</p></div>`;
    const cls = entry.format === 'link' || entry.format === 'email' ? 'link' : '';
    return h`<p class="entry-preview ${cls}">${marked}</p>`;
  }

  function sizeFact(entry) {
    if (entry.kind === 'image') return `${I18n.num(entry.width)}×${I18n.num(entry.height)} · ${I18n.size(entry.size)}`;
    if (entry.kind !== 'text') return '';
    if (entry.lines > 1) return t('{n} lines', { n: I18n.num(entry.lines) });
    return t('{n} characters', { n: I18n.num(entry.length) });
  }

  /** Small facts under the content: format, copies, origin, size. */
  function facts(entry, { format = true } = {}) {
    const info = describe(entry);
    const items = [];
    if (format) items.push(h`<span class="format-name">${t(info.label)}</span>`);
    if (entry.copies > 1) items.push(h`<span title="${t('Times copied')}">${icon('copy')}${t('{n}×', { n: I18n.num(entry.copies) })}</span>`);
    if (entry.origin === 'manual' && entry.kind !== 'secret') items.push(h`<span>${icon('edit')}${t('Added by you')}</span>`);
    const size = sizeFact(entry);
    if (size) items.push(h`<span>${size}</span>`);
    if (entry.note && entry.kind !== 'secret') items.push(h`<span title="${entry.note}">${icon('info')}${t('Has a note')}</span>`);
    return items;
  }

  /** Username chip, masked password with eye and copy, and the address. */
  function secret(entry, revealed) {
    const shown = revealed != null;
    const user = entry.username
      ? h`<span class="user-chip">${icon('user')}<span>${entry.username}</span>
          <button class="icon-button small" data-action="copy-username" title="${t('Copy username')}">${icon('copy')}</button></span>`
      : '';
    const left = revealed?.left ?? 1;
    return h`<div class="secret-line">
      ${user}
      <span class="secret-field">
        <span class="secret-value ${shown ? 'revealed' : 'masked'}">${shown ? revealed.value : MASK}</span>
        ${shown ? h`<span class="reveal-timer" style="--left:${left}" title="${t('Hides again by itself')}"></span>` : ''}
        <button class="icon-button small" data-action="reveal" aria-pressed="${shown}" title="${shown ? t('Hide password') : t('Show password')}">${icon(shown ? 'eye-off' : 'eye')}</button>
        <button class="icon-button small" data-action="copy" title="${t('Copy password')}">${icon('copy')}</button>
      </span>
      ${entry.url ? h`<a class="url-link" href="${/^https?:\/\//i.test(entry.url) ? entry.url : `https://${entry.url}`}" data-action="open-url">${entry.url}</a>` : ''}
    </div>`;
  }

  window.EntryView = { tile, preview, facts, secret, sizeFact, MASK };
})();
