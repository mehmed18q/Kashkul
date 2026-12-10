/* Markup for the pieces of an entry: its icon tile, content preview, facts, the
 * masked password field and a card's fields. Used by the timeline, the details
 * drawer and the quick picker, so an entry looks the same everywhere. */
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
    if (entry.kind === 'card') return t('{n} fields', { n: I18n.num(entry.fields || 0) });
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
    if (entry.origin === 'manual' && entry.kind !== 'secret' && entry.kind !== 'card') items.push(h`<span>${icon('edit')}${t('Added by you')}</span>`);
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

  /** A card's groups of fields; each field is a button that copies its value.
   * ``limit`` shows only the first fields, with a link to the rest. */
  function card(entry, search = '', { limit = Infinity } = {}) {
    let left = limit;
    const groups = (entry.groups || []).map((group, g) => {
      const fields = group.fields.slice(0, Math.max(0, left));
      left -= fields.length;
      if (!fields.length) return '';
      return h`<section class="card-group">
        ${group.title ? h`<h4><bdi>${raw(highlight(group.title, search))}</bdi></h4>` : ''}
        <div class="card-fields">${fields.map(
          (field, f) => h`<button class="card-field" data-action="copy-field" data-group="${g}" data-field="${f}"
              title="${field.value ? t('Copy {name}', { name: field.name || field.value }) : ''}" ${field.value ? '' : h`disabled`}>
            <span class="card-name"><bdi>${raw(highlight(field.name, search))}</bdi></span>
            <span class="card-value"><bdi>${raw(highlight(field.value, search))}</bdi></span>
            ${icon('copy', 'card-copy')}
          </button>`
        )}</div>
      </section>`;
    });
    const total = entry.fields || 0;
    const more = total > limit ? h`<button class="link-button card-more" data-action="details">${t('Show all {n} fields', { n: I18n.num(total) })}</button>` : '';
    return h`<div class="card-groups">${groups}${more}</div>`;
  }

  window.EntryView = { tile, preview, facts, secret, card, sizeFact, MASK };
})();
