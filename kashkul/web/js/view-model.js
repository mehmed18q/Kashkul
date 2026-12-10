/* What the interface knows about entries and views, without touching the DOM:
 * format and view descriptions, headlines and grouping by day. Shared by the
 * main window and the quick picker, and tested in Node. */
(() => {
  'use strict';
  const t = (key, params) => I18n.t(key, params);

  /** Text formats detected by Kashkul (see kashkul/core/formats.py). */
  const FORMATS = {
    text: { icon: 'text', label: 'Text' },
    link: { icon: 'link', label: 'Link' },
    email: { icon: 'at', label: 'Email' },
    number: { icon: 'hash', label: 'Number' },
    color: { icon: 'palette', label: 'Color' },
    json: { icon: 'braces', label: 'JSON', mono: true },
    command: { icon: 'terminal', label: 'Command', mono: true },
    code: { icon: 'code', label: 'Code', mono: true },
    path: { icon: 'file', label: 'Path', mono: true },
  };
  const KINDS = {
    image: { icon: 'image', label: 'Image' },
    secret: { icon: 'key', label: 'Password' },
    card: { icon: 'card', label: 'Card' },
  };
  /** Formats offered when the user chooses one by hand. */
  const CHOOSABLE = ['auto', 'text', 'command', 'code', 'json', 'link', 'path'];

  const VIEWS = {
    all: {
      title: 'History',
      subtitle: 'Everything you copied, newest first',
      empty: ['history', 'Nothing copied yet', 'Copy something anywhere and it appears here, with the time you copied it.'],
    },
    pinned: {
      title: 'Pinned',
      subtitle: 'Always at hand and never trimmed',
      empty: ['pin', 'Nothing pinned', 'Pin what you paste often: it stays here and at the top of the quick picker.'],
    },
    saved: {
      title: 'Saved',
      subtitle: 'Snippets you added or gave a title; never trimmed',
      empty: ['bookmark', 'Keep snippets you reuse', 'Save a command, an address or a template with a title, so you can always find it.'],
      action: ['New snippet', 'text'],
    },
    secrets: {
      title: 'Passwords',
      subtitle: 'Encrypted, and hidden until you ask',
      empty: ['shield', 'Keep passwords safe', 'Passwords are encrypted with a key kept in your system keyring and never shown until you press the eye.'],
      action: ['New password', 'secret'],
    },
    cards: {
      title: 'Cards',
      subtitle: 'Your details in fields you name; every value copies with a click',
      empty: ['card', 'Keep your details at hand', 'Make a card for yourself, an account or a company: name each field as you like, and copy any value with one click.'],
      action: ['New card', 'card'],
    },
    text: { title: 'Text', subtitle: 'Words, numbers and addresses', empty: ['text', 'No text yet', ''] },
    links: { title: 'Links', subtitle: 'Web addresses you copied', empty: ['link', 'No links yet', ''] },
    commands: { title: 'Commands & code', subtitle: 'Shell commands, code, JSON and paths', empty: ['terminal', 'No commands yet', ''] },
    colors: { title: 'Colors', subtitle: 'Hex, RGB and HSL values', empty: ['palette', 'No colors yet', ''] },
    images: { title: 'Images', subtitle: 'Screenshots and copied pictures', empty: ['image', 'No images yet', ''] },
  };

  const SORTS = {
    recent: 'Last copied',
    created: 'First copied',
    copies: 'Most copied',
    title: 'Title',
  };

  /** Icon, label and presentation of an entry, from its kind and format. */
  function describe(entry) {
    if (KINDS[entry.kind]) return { ...KINDS[entry.kind], format: entry.kind, mono: false };
    const format = FORMATS[entry.format] ? entry.format : 'text';
    return { ...FORMATS[format], format, mono: !!FORMATS[format].mono };
  }

  /** The line that names an entry: its title, or the start of its content. */
  function headline(entry) {
    if (entry.title) return entry.title;
    if (entry.kind === 'image') return t('Image {w}×{h}', { w: I18n.num(entry.width || 0), h: I18n.num(entry.height || 0) });
    if (entry.kind === 'secret') return t('Untitled password');
    if (entry.kind === 'card') return t('Untitled card');
    // Several lines read best as one: "{ "service": "orders", "replicas": 3, … }".
    return (entry.preview || '').replace(/\s+/g, ' ').trim();
  }

  /** Consecutive entries of the same day, in the order given (newest first). */
  function groupByDay(entries, field = 'copied', now = Date.now()) {
    const groups = [];
    for (const entry of entries) {
      const key = I18n.dayKey(entry[field]);
      let group = groups[groups.length - 1];
      if (!group || group.key !== key) {
        group = { key, ...I18n.day(entry[field], now), entries: [] };
        groups.push(group);
      }
      group.entries.push(entry);
    }
    return groups;
  }

  /** Whether a list should be grouped by day: only when it is ordered by a date. */
  const groupable = (sort) => sort === 'recent' || sort === 'created';

  function cssColor(text) {
    return /^(#[0-9a-f]{3,8}|(rgb|hsl)a?\([^()]*\))$/i.test((text || '').trim()) ? text.trim() : '';
  }

  window.ViewModel = { FORMATS, KINDS, CHOOSABLE, VIEWS, SORTS, describe, headline, groupByDay, groupable, cssColor };
})();
