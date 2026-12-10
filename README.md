# Kashkul

A clipboard history, snippet keeper and password vault for the Linux desktop. Everything you copy
or cut is kept with the time you copied it; a global shortcut opens a quick picker to copy it back.

> **کشکول** — مدیریت کلیپ‌بورد و رمزها: تاریخچهٔ خودکار هر چه کپی یا کات می‌کنید همراه با تاریخ و
> ساعت، یادداشت‌های عنوان‌دار برای دستورها و متن‌های پرکاربرد، سنجاق کردن، رمزهای رمزنگاری‌شده که
> فقط با دکمهٔ چشم دیده می‌شوند، و کلید میان‌بری که از هر جا پنجرهٔ انتخاب سریع را باز می‌کند. پوستهٔ
> روشن/تیره، رابط فارسی (با تقویم شمسی) و انگلیسی.

![Kashkul: today's copies with their times](site/screenshots/main-light.png)

| Quick picker                                 | Passwords                                       | Persian interface                               |
| -------------------------------------------- | ----------------------------------------------- | ----------------------------------------------- |
| ![Quick picker](site/screenshots/picker.png) | ![Passwords](site/screenshots/passwords.png)     | ![Persian](site/screenshots/persian.png)        |

## Features

- **History, by date.** Text and images you copy or cut anywhere are recorded, grouped under day
  headings (Today, Yesterday, weekdays, dates) with the time of every copy. Copying the same thing
  again moves it to the top and counts it. Copies are recognized as links, commands, code, JSON,
  paths, colors, emails or numbers, and shown accordingly.
- **Quick picker.** A global shortcut (Ctrl+Alt+V by default) opens a floating picker on the screen
  under the mouse: type to search, ↑/↓ and Enter to copy, Alt+1…9 for the first nine, Tab to switch
  between Recent, Pinned, Saved, Passwords and Cards. It closes after copying, so you paste right away.
- **Saved snippets.** Add commands, addresses or templates by hand with a title and a note, or give
  any copied entry a title. Anything titled, added by hand or pinned is kept forever; plain history is
  trimmed to the limits you choose (a count, an age).
- **Pins** keep favorites at hand: pinned entries lead the quick picker.
- **Passwords.** Title, username, password, address and note. Values are encrypted with AES-256-GCM
  using a key kept in the system keyring (GNOME Keyring) and are masked everywhere until you press
  the eye; they hide again by themselves. A copied password is removed from the clipboard after 30
  seconds and marked so other clipboard managers skip it. A generator and a strength meter help
  choose good ones.
- **Cards.** Keep details you hand out often (account IDs, a username, a phone number, company or
  bank details) on a card: give it a title, name each field yourself, and group fields under
  headings if you like. Every value is copied with one click, and the whole card as text. A card
  can also be typed or pasted as text (`* Group:` then `- Name: value` lines). In the quick
  picker, the Cards tab lists each value on its own, so typing a field's name finds it.
- **Respectful recording.** Copies that password managers (KeePassXC, Bitwarden…) mark as secret are
  never kept, even when GNOME later restores them without the mark. Recording can be paused from
  the sidebar, the tray or `kashkul --pause`.
- **Search everywhere**: titles, notes, content, usernames and addresses. Persian and Arabic letter
  variants (ی/ي، ک/ك), the zero-width non-joiner and Persian digits match each other.
- Undo for every deletion, details panel with the full content, sorting by last copy, first copy,
  copy count or title, light, dark and system themes, six palettes, two densities, English and
  Persian (right to left, Solar Hijri dates), tray icon, start at login.

## Install

Ubuntu 24.04+ (amd64): add the APT repository from the
[project site](https://mehmed18q.github.io/Kashkul/) (updates then arrive with `apt upgrade`), or
download the `.deb` from the [latest release](https://github.com/mehmed18q/Kashkul/releases/latest)
and run `sudo apt install ./kashkul_*.deb`. It includes its own Python and Qt runtime; GNOME Keyring (which
Ubuntu has) keeps the password key.

## Run from source

Requirements: Python 3.11+; a system tray is optional.

```bash
./kashkul.sh                 # creates .venv on first run, then starts Kashkul
./kashkul.sh --hidden        # start in the tray (what login autostart uses)
./kashkul.sh --popup         # open or close the quick picker (bound to the shortcut)
./kashkul.sh --add "docker system prune -af" --title "Free disk space"
echo "some text" | ./kashkul.sh --add -
./kashkul.sh --pause         # pause or resume recording
./kashkul.sh --quit
./kashkul.sh --home /tmp/k   # a separate profile in one directory
```

On first start Kashkul registers its shortcut with GNOME (Settings → Keyboard → Custom Shortcuts
shows it as "Kashkul quick picker") and adds a login autostart entry; both can be turned off in
Settings. On other desktops, Settings shows the command to bind yourself.

Settings live in `~/.config/kashkul/settings.json`, logs in `~/.config/kashkul/logs/`, and the
history in `~/.local/share/kashkul/kashkul.db` (private to your user; password values in it are
ciphertext).

## How it works on Wayland

Three desktop restrictions shape Kashkul:

1. **Reading the clipboard.** A Wayland application may only read the clipboard while it has
   keyboard focus, so a clipboard history would miss everything copied elsewhere. Kashkul runs
   through XWayland, where every client is told about clipboard changes; GNOME mirrors the Wayland
   clipboard there, so copies from any application arrive.
2. **Global shortcuts.** Applications cannot listen to keys they have no focus for. The desktop owns
   the shortcut and runs `kashkul --popup`, which reaches the running instance over a private
   socket using the standard library only (about 0.1 s, without loading Qt).
3. **Focus.** GNOME gives keyboard focus to the first window a program shows, but not to windows it
   shows later without a click or key press of its own (a shortcut pressed in another application
   or a click on the tray does not count). So Kashkul is a small daemon (clipboard, storage, tray)
   plus interface processes that each show one window: the quick picker is started ahead of time
   and replaced after it closes; the main window is started when asked for and ends when closed to
   the background, so the web engine's memory is only used while a window is open. They talk to the
   daemon through an authenticated socket; the picker gets a narrow set of commands.

## Keyboard

Main window: `Ctrl+N` new snippet · `Ctrl+Shift+N` new password · `/` search · `↑`/`↓` move ·
`Enter` copy · `Space` details · `E` edit · `P` pin · `Delete` delete · `Ctrl+1…5` views ·
`Ctrl+,` settings · `Esc` close or clear.

Quick picker: `Enter` copy and close · `Shift+Enter` copy the username · `Ctrl+E` show or hide a
password · `Alt+1…9` copy one of the first nine · `Tab` next tab · `Ctrl+P` pin · `Ctrl+O` open
Kashkul · `Esc` clear the search or close.

## Architecture

```
kashkul/
  core/        the domain, no Qt and no I/O: entries, cards (named fields; their text form),
               format detection (a list of detectors),
               capture rules (a chain: paused, password-manager mark, remembered secret, blank,
               images off, too large, repeat), retention, views as specifications, settings,
               accelerators, password generation
  infra/       adapters without Qt: SQLite repository (WAL, migrations, soft delete), vault
               (key providers: Secret Service, then a private key file; AES-GCM cipher), GNOME
               shortcuts through gsettings, the settings file
  platform/    Qt adapters: clipboard watcher and writer, the instance socket, background tasks
  app.py       application service: the only entry point for user intentions
  client.py    talking to a running instance with the standard library only
  ui/          hub (the daemon's socket: command-line launches and interface processes), tray,
               routes (named commands per role), remote (the interface side of the socket),
               bridge (WebChannel ↔ dispatcher), window and picker (the two interface windows)
  desktop.py   command line and composition roots of the daemon and both interface processes
  web/         the interface: vanilla JS modules (store → view model → renderers), CSS tokens;
               index.html for the main window, picker.html for the quick picker
```

Rules: the core never imports Qt; the interface never changes state itself but asks the
Application through a router, which both windows share (the picker gets a narrower one); every
collaborator is injected, so tests replace the desktop, the keyring and the clipboard with fakes.

## Development

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -t .     # domain, storage, vault, app, socket
node --test tests/js/*.test.cjs                          # interface logic and translations
.venv/bin/python scripts/screens.py /tmp/shots main dark fa details settings picker picker-fa
.venv/bin/ruff check kashkul tests scripts && .venv/bin/ruff format --check kashkul tests scripts
python3 scripts/build_ubuntu24.py                        # the release .deb, built and tested in Docker
```

Releases: see [packaging/RELEASE.md](packaging/RELEASE.md).

The screenshot script fills a temporary profile with sample entries and renders offscreen; it never
touches the desktop, the keyring or the real history.

## License and credits

© 2026 · Development by [Sadeq Kiomarsi](https://github.com/mehmed18q) ·
[github.com/mehmed18q/Kashkul](https://github.com/mehmed18q/Kashkul)
