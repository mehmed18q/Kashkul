const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { load, WEB } = require('./harness.cjs');

test('translates with parameters and falls back to English', () => {
  const { I18n } = load();
  assert.equal(I18n.t('{n} entries', { n: 3 }), '3 entries');
  I18n.setLanguage('fa');
  assert.equal(I18n.t('History'), 'تاریخچه');
  assert.equal(I18n.t('Not a known string'), 'Not a known string');
  assert.equal(I18n.num(1234), '۱٬۲۳۴');
  assert.equal(document_dir(I18n), 'rtl');
});

function document_dir(I18n) {
  return I18n.language === 'fa' ? 'rtl' : 'ltr';
}

test('days are named relative to today', () => {
  const { I18n } = load();
  const now = new Date(2026, 11, 1, 15, 0).getTime();
  assert.equal(I18n.day(new Date(2026, 11, 1, 8, 0).getTime(), now).label, 'Today');
  assert.equal(I18n.day(new Date(2026, 10, 30, 23, 59).getTime(), now).label, 'Yesterday');
  assert.equal(I18n.day(new Date(2026, 10, 28, 12, 0).getTime(), now).label, 'Saturday');
  assert.match(I18n.day(new Date(2026, 9, 3, 12, 0).getTime(), now).label, /3 October/);
  assert.equal(I18n.dayKey(new Date(2026, 0, 5, 1, 0).getTime()), '2026-01-05');
});

test('the Persian interface uses the Jalali calendar', () => {
  const { I18n } = load();
  I18n.setLanguage('fa');
  const now = new Date(2026, 11, 1, 15, 0).getTime();
  const old = I18n.day(new Date(2026, 9, 3, 12, 0).getTime(), now).label;
  assert.match(old, /مهر/); // 3 October 2026 is 11 Mehr 1405
  assert.match(I18n.dateTime(now), /آذر ۱۴۰۵/);
});

test('relative times', () => {
  const { I18n } = load();
  const now = Date.now();
  assert.equal(I18n.ago(now - 10_000, now), 'just now');
  assert.equal(I18n.ago(now - 5 * 60_000, now), '5 min ago');
  assert.equal(I18n.ago(now - 3 * 3_600_000, now), '3 h ago');
  assert.equal(I18n.size(2048), '2 KB');
});

test('every interface string has a Persian translation', () => {
  const sandbox = load();
  const catalog = sandbox.KashkulPersian;
  const keys = new Set();
  const sources = fs.readdirSync(path.join(WEB, 'js')).filter((name) => name.endsWith('.js') && name !== 'fa.js');
  for (const name of sources) {
    const text = fs.readFileSync(path.join(WEB, 'js', name), 'utf8');
    for (const match of text.matchAll(/\bt\('((?:[^'\\]|\\.)+)'/g)) keys.add(match[1].replace(/\\'/g, "'"));
  }
  for (const page of ['index.html', 'picker.html']) {
    const html = fs.readFileSync(path.join(WEB, page), 'utf8');
    for (const match of html.matchAll(/data-t(?:-title|-placeholder|-aria)="([^"]+)"/g)) keys.add(match[1]);
    for (const match of html.matchAll(/<[^>]*\sdata-t[\s>][^<]*/g)) {
      const text = match[0].replace(/^[^>]*>/, '').trim();
      if (text) keys.add(text.replace(/&amp;/g, '&'));
    }
  }
  const { VIEWS, SORTS, FORMATS, KINDS } = sandbox.ViewModel;
  for (const view of Object.values(VIEWS)) {
    keys.add(view.title).add(view.subtitle).add(view.empty[1]);
    if (view.empty[2]) keys.add(view.empty[2]);
    if (view.action) keys.add(view.action[0]);
  }
  for (const value of [...Object.values(SORTS), ...Object.values(FORMATS).map((f) => f.label), ...Object.values(KINDS).map((k) => k.label)]) keys.add(value);
  const missing = [...keys].filter((key) => !(key in catalog));
  assert.deepEqual(missing, []);
});
