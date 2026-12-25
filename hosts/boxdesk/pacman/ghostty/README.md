# Ghostty with Arabic (right-to-left) support

boxdesk's Ghostty: official Ghostty source plus the RTL patches of ghostty-org/ghostty#15386 (by
LordVersA, MIT), so Arabic letters join and lines read right to left, herdr panes included. Stock
Ghostty can't do this until upstream ships its own support (ghostty#1442, planned for 2027).

## How it stays up to date

Nobody needs to watch it. A new Ghostty release reaches boxdesk like any other update, a little later:

```
Ghostty tags vX.Y.Z
  └─ daily: .github/workflows/ghostty-rtl-update.yml
       ├─ patches apply ─ build ─ unit tests ─ Arabic render test ─ release ─ main
       │                                                                      └─ omarchy update installs it
       └─ patches don't fit, or a test fails
            └─ Claude Code ports the patches ─ the same build and tests ─ pull request
                 └─ Ahmed merges ─ ghostty-rtl.yml releases ─ omarchy update installs it
```

- **The hold.** `hold` makes boxdesk add `IgnorePkg = ghostty ghostty-shell-integration
  ghostty-terminfo` to `/etc/pacman.conf`, so `omarchy update` never installs Omarchy's Ghostty
  (no Arabic) over this one. `pacman -U` still installs these builds. `boxdesk apply pkgs` writes
  the line; `omarchy/hooks/pre-refresh-pacman.d/50-boxdesk-hold` puts it back after
  `omarchy refresh pacman` rewrites the file.
- **Install.** `omarchy/hooks/post-update.d/40-boxdesk-local-pkgs` runs in every `omarchy update`:
  it fast-forwards `~/src/dotfiles` (only on a clean main) and runs `boxdesk apply local-pkgs`,
  which downloads the release named by the PKGBUILD's version, checks its SHA256SUMS and installs it.
- **Arch rebuilds.** When Arch rebuilds its ghostty for the same release (a library it links
  changed), the daily run bumps `pkgrel` and rebuilds, so this build never links a library Arch has
  moved on from (`_archbuild` in the PKGBUILD records which Arch build it matches).
- **Visibility.** `boxdesk plan pkgs` and `boxdesk status` show the hold and any newer Ghostty in
  the repos that waits for its Arabic build. A run that can't finish opens a GitHub issue; until
  then boxdesk keeps the Arabic Ghostty it has.

## Tests

Nothing is released unless all of them pass:

1. **Unit tests** (`check()` in the PKGBUILD): the whole upstream suite, including the RTL tests the
   patches add. `tests/zig-tests.txt` lists every RTL test by name and the build fails if one is
   missing, so a port can't drop a test quietly.
2. **Arabic render test** (`tests/`): runs the built Ghostty in a headless X server with boxdesk's
   fonts and Arabic font mapping, prints `cases.sh`, screenshots it, and `check.py` measures the
   pieces of ink on each line in terminal cells. A joined word is one piece and a broken one is a
   piece per letter, so it checks joining, right-to-left letter and word order, Arabic inside
   English, digits, bold and colour changes mid-word, and the herdr pane border. `expected.txt` is
   what a working build draws. **Stock Ghostty must fail it**, which shows the test can tell the
   difference.

Each release carries the render test's screenshot (`arabic-render-test.png`) and report.

## Files

| File | What |
| --- | --- |
| `PKGBUILD` | Omarchy's recipe plus the patches; `_upstream` is the release (or commit) it builds |
| `000N-*.patch` | the RTL support, one patch per commit of #15386 |
| `build-data-llvm.patch` | Omarchy's linker fix |
| `hold`, `prebuilt` | boxdesk: hold the stock packages; install from the GitHub release, never build here |
| `tests/` | the Arabic render test and the list of RTL unit tests |
| `ci/` | build, test, release check, version update, and the instructions for Claude's port |

`ci/local-check.sh` runs the whole build and every test in a container, but never on boxdesk:
the build needs about 8 GB of memory.

## When upstream ships RTL support

The patches will stop fitting and Claude's port will say upstream does it now. Then delete this
folder (the hold goes with it at the next `boxdesk apply pkgs`) and boxdesk is back on stock Ghostty.
