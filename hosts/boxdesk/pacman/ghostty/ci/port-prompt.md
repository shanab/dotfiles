# Port Ghostty's Arabic/RTL patches to a new release

You are running unattended in a GitHub Actions job of a public dotfiles repository. Nobody can
answer questions, so decide, act, and write down what you did. Your working tree is the repository;
the package is `hosts/boxdesk/pacman/ghostty`. Read its `PKGBUILD` header and `README.md` first.

## The situation

The package is Ghostty (a terminal) with Arabic right-to-left support: official Ghostty source plus
five patches (`000N-*.patch`, from ghostty-org/ghostty#15386 by LordVersA) and Omarchy's
`build-data-llvm.patch`. `ci/update.sh` has just pointed the `PKGBUILD` at the new release
`$TAG` (fields `_version`, `_upstream`, `pkgver`, `pkgrel`, `_zigver`, `_archbuild`, checksums), but
something no longer fits. What went wrong is in `$FAILURE_LOG`: a patch that doesn't apply,
a Zig version, a failed build, failed unit tests, or a failed Arabic render test.

## Your job

Make the package build and pass every test on `$TAG` with the Arabic support working as before.

1. Clone upstream at the release, apply the patches with git, resolve conflicts:
   `git clone --filter=blob:none https://github.com/ghostty-org/ghostty /tmp/ghostty`,
   `git -C /tmp/ghostty checkout -b rtl $TAG`, then `git -C /tmp/ghostty am -3` each `000N` patch
   in order. Resolve each conflict by keeping upstream's new code and re-applying what the patch
   meant to do; adapt the patch code to upstream API changes. Keep the behaviour: bidi reordering,
   Arabic joining across style changes, per-segment direction at box-drawing borders,
   `bidi-direction`, cursor mapping.
2. Write the result back as patch files:
   `git -C /tmp/ghostty format-patch --zero-commit --no-signature --no-stat -o <dir> $TAG..rtl`,
   copy them over the old ones. If names change, update `_patches` in the `PKGBUILD`. Keep one
   patch per original commit where you can.
3. If `build-data-llvm.patch` or the build flags no longer fit, look at Omarchy's current recipe for
   the same release and follow it:
   `curl -fsSL https://raw.githubusercontent.com/omacom/omarchy-pkgs/master/pkgbuilds/ghostty/PKGBUILD`
   (and `build-data-llvm.patch` next to it). There is no GitHub token in this job.
   If the release needs a Zig that isn't on ziglang.org's download index, use what Omarchy uses.
4. Update checksums: `sha256sum` each changed local file and put it in `sha256sums`, in order.
5. Verify with `hosts/boxdesk/pacman/ghostty/ci/local-check.sh /tmp/render`. It builds in an
   Arch container (15 to 30 minutes), runs every upstream unit test (`check()`), checks every RTL
   test in `tests/zig-tests.txt` still exists, and runs the Arabic render test. It must end with
   `9/9 cases pass` for this build and `ok: stock Ghostty fails the Arabic test`. Read
   `/tmp/render/rtl/report.txt` and look at `/tmp/render/rtl/screen.png`. Fix and repeat until it passes.

## Rules

- Change only the `PKGBUILD` and the `*.patch` files in `hosts/boxdesk/pacman/ghostty`. Never change
  `tests/`, `ci/`, `.github/` or anything else. The job rejects your work if you do.
- Never make a test pass by weakening it: don't delete, skip or loosen any test in the patches or
  upstream, and every name in `tests/zig-tests.txt` must still exist as a `test "<name>"` block.
  If a test can't pass, leave it failing and explain why in your notes.
- Don't commit, push or open pull requests; the job does that after checking your work.
- The repository is public: write nothing personal, no machine names, addresses or tokens.
- If upstream Ghostty now supports right-to-left text itself (see ghostty-org/ghostty#1442), stop
  porting and say so in your notes: the right move is then to drop these patches.

## When you finish

Write `$PORT_NOTES` in Markdown, for the owner reviewing the pull request: what didn't fit and why,
how you resolved each conflict, anything you are unsure of, and the result of the last
`local-check.sh` run (paste the render test report). Start it with one line: `Result: PASS` if
the last local-check passed, `Result: FAIL` otherwise.
