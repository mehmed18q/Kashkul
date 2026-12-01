/* Interface localization. English strings are the keys; catalogs translate them.
 * Static markup opts in with data-t (text), data-t-title, data-t-placeholder and
 * data-t-aria. User data (copied text, titles, usernames) is never translated.
 *
 * Dates follow the language: the Persian interface shows the Solar Hijri
 * (Jalali) calendar and Persian digits, through Intl. */
(() => {
  'use strict';
  const catalogs = { fa: window.KashkulPersian || {} };
  const LOCALES = { en: 'en-GB', fa: 'fa-IR' };
  const RTL = new Set(['fa']);
  const DAY = 86_400_000;
  let language = 'en';
  let formats = {};

  function t(key, params) {
    let text = catalogs[language]?.[key] ?? key;
    if (params) text = text.replace(/\{(\w+)\}/g, (_, name) => (name in params ? params[name] : ''));
    return text;
  }

  function buildFormats() {
    const locale = LOCALES[language] || LOCALES.en;
    formats = {
      number: new Intl.NumberFormat(locale),
      decimal: new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }),
      time: new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit', hour12: false }),
      weekday: new Intl.DateTimeFormat(locale, { weekday: 'long' }),
      date: new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'long', year: 'numeric' }),
      dateNoYear: new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'long' }),
      year: new Intl.DateTimeFormat(locale, { year: 'numeric' }),
    };
  }
  buildFormats();

  const num = (value) => formats.number.format(value);

  /** Local calendar day, used to group entries ("2026-12-01"). */
  function dayKey(ms) {
    const d = new Date(ms);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }

  function startOfDay(ms) {
    const d = new Date(ms);
    d.setHours(0, 0, 0, 0);
    return d.getTime();
  }

  /** A heading for a day: "Today", "Yesterday", a weekday this week, otherwise the date. */
  function day(ms, now = Date.now()) {
    const days = Math.round((startOfDay(now) - startOfDay(ms)) / DAY);
    const sameYear = formats.year.format(ms) === formats.year.format(now);
    const date = (sameYear ? formats.dateNoYear : formats.date).format(ms);
    if (days === 0) return { label: t('Today'), detail: `${formats.weekday.format(ms)} · ${date}` };
    if (days === 1) return { label: t('Yesterday'), detail: `${formats.weekday.format(ms)} · ${date}` };
    if (days > 1 && days < 7) return { label: formats.weekday.format(ms), detail: date };
    return { label: date, detail: formats.weekday.format(ms) };
  }

  const time = (ms) => formats.time.format(ms);
  /** "Tuesday 1 December 2026, 11:39" (composed, because ICU's Persian pattern reads oddly). */
  const dateTime = (ms) => `${formats.weekday.format(ms)} ${formats.date.format(ms)}${t(',')} ${formats.time.format(ms)}`;

  function ago(ms, now = Date.now()) {
    const seconds = Math.max(0, Math.round((now - ms) / 1000));
    if (seconds < 45) return t('just now');
    if (seconds < 3600) return t('{n} min ago', { n: num(Math.max(1, Math.round(seconds / 60))) });
    if (seconds < 86400) return t('{n} h ago', { n: num(Math.floor(seconds / 3600)) });
    if (seconds < 86400 * 30) return t('{n} d ago', { n: num(Math.floor(seconds / 86400)) });
    return (formats.year.format(ms) === formats.year.format(now) ? formats.dateNoYear : formats.date).format(ms);
  }

  function size(bytes) {
    if (bytes < 1024) return t('{n} B', { n: num(bytes) });
    if (bytes < 1024 * 1024) return t('{n} KB', { n: formats.decimal.format(bytes / 1024) });
    return t('{n} MB', { n: formats.decimal.format(bytes / 1024 / 1024) });
  }

  function apply(root = document) {
    root.querySelectorAll('[data-t]').forEach((element) => {
      element.dataset.key ??= element.textContent.trim();
      element.textContent = t(element.dataset.key);
    });
    for (const [data, attribute] of [
      ['tTitle', 'title'],
      ['tPlaceholder', 'placeholder'],
      ['tAria', 'aria-label'],
    ]) {
      const selector = `[data-${data.replace(/[A-Z]/g, (c) => '-' + c.toLowerCase())}]`;
      root.querySelectorAll(selector).forEach((element) => {
        element.setAttribute(attribute, t(element.dataset[data]));
      });
    }
  }

  function setLanguage(next) {
    language = LOCALES[next] ? next : 'en';
    buildFormats();
    document.documentElement.lang = language;
    document.documentElement.dir = RTL.has(language) ? 'rtl' : 'ltr';
    apply();
  }

  window.I18n = {
    t,
    num,
    dayKey,
    day,
    time,
    dateTime,
    ago,
    size,
    apply,
    setLanguage,
    get language() {
      return language;
    },
  };
})();
