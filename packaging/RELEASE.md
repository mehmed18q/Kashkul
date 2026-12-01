# Releasing Kashkul

The baseline is **Ubuntu 24.04 amd64**: the bundle is frozen inside an Ubuntu 24.04
container, so it needs no newer GLIBC than 2.39 and runs on 24.04 and later.

## Build locally

```bash
python3 scripts/build_ubuntu24.py        # Docker: builds the image, the .deb, and runs the bundle under Xvfb
sudo apt install ./dist/kashkul_1.0.0-1_amd64.deb
```

`scripts/build_deb.py --local` builds a package on the host for that machine only.
`tests/bundle_smoke.py` starts the frozen daemon, its main window and quick picker processes,
adds an entry from the command line and quits, with a throwaway profile.

## Publish (GitHub Actions)

`.github/workflows/release.yml` builds and tests the package on every tag `v<version>-<revision>`
(for example `v1.0.0-1`, matching `kashkul.VERSION` and `DEBIAN_REVISION`) and attaches it to a
GitHub release. Nothing needs to be configured for that.

The signed APT repository and the site on GitHub Pages are published by the same workflow once
signing is set up (until then that job is skipped):

1. **Settings → Pages**: source **GitHub Actions**.
2. **Settings → Environments → github-pages**: allow the `master` branch and a tag rule `v*-*`.
3. Create a dedicated OpenPGP signing key (RSA 3072+ or Ed25519) and keep a backup; the key must
   stay the same so installed systems keep receiving updates. Never commit it.
4. **Actions secrets**: `APT_SIGNING_KEY` (armored private key) and `APT_SIGNING_PASSPHRASE`.
   **Actions variable**: `APT_SIGNING_FINGERPRINT` (full fingerprint).
5. Run the workflow by hand with `publish` checked, or push the next tag.

The site source is `site/`; `scripts/create_apt_repository.py` fills in the version and the
install commands. Screenshots come from `scripts/screens.py` (`main dark reveal fa picker`).
