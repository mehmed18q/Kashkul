# Changelog

## Unreleased

- Cards: a title over fields you name yourself, optionally in groups, such as the IDs, username
  and phone number of an account. Each value copies with one click (without becoming history),
  the whole card copies as text, and a card can be typed or pasted as text. A Cards view in the
  sidebar (`Ctrl+5`), New card in the New menu and the tray, and a Cards tab in the quick picker
  that lists every value on its own.

## 1.0.1 — 2026-12-01

- The Kashkul logo in the window: the sidebar, the loading screen, the quick picker and About.
- APT repository: install and update with `apt` from the project site.

## 1.0.0 — 2026-12-01

First release.

- History of everything copied or cut (text and images), grouped by day with the time of each copy;
  repeated copies move to the top and are counted. Formats are recognized: links, commands, code,
  JSON, paths, colors, emails, numbers.
- Quick picker on a global shortcut (registered with GNOME), with search, tabs, number keys and a
  preview; it gets keyboard focus on GNOME Wayland and closes after copying.
- Snippets added by hand, titles and notes on any entry, pins; kept entries are never trimmed.
- Password vault: AES-256-GCM with the key in the system keyring, masked values with a reveal
  timer, a generator and strength meter, the clipboard cleared after copying a password.
- Copies marked secret by password managers are never kept, including when GNOME restores them.
- Search across titles, notes, content, usernames and addresses, tolerant of Persian/Arabic letter
  variants; sorting; undo for deletions; clear history.
- Light, dark and system themes, palettes, densities; English and Persian (Solar Hijri dates).
- Tray icon, start at login, command line: `--popup`, `--add`, `--pause`, `--quit`, `--home`.
- A small background daemon; the main window and the quick picker are processes of their own, so
  they get keyboard focus on GNOME Wayland and the web engine only uses memory while a window is open.
- Ubuntu 24.04+ package (.deb), built and tested in Ubuntu 24.04.
