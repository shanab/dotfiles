# boxdesk gotchas

- `boxdesk status` "installed" only means the declared parts are applied; anything not declared isn't checked.
- `boxdesk apply pkgs|os|unlock` needs a sudo window (`omarchy-sudo-passwordless N`); `unlock` also rebuilds the UKI.
- Ghostty is a local build with Arabic support (`hosts/boxdesk/pacman/ghostty`, see its README): pacman
  holds the stock `ghostty*` packages (IgnorePkg), so `omarchy update` prints "ignoring package
  upgrade" for them. That's intended: the next release arrives as the Arabic build, ported and tested
  by GitHub Actions. Never `pacman -S ghostty` over it, and never build it here (it needs about 8 GB).
- Omarchy's pacman hook `05-omarchy-passwordless-revoke.hook` cancels the sudo window when
  `omarchy-settings` is upgraded, so a big Omarchy update stops half-way (packages done, migrations
  not). Re-run `boxdesk apply os` with a fresh window; don't reboot before the migrations and boot check finish.
- Omarchy migrations can rewrite files symlinked into this repo (`omarchy/hypr/monitors.lua`, bashrc,
  foot.ini): review `git diff` after an update. 4.6 dropped the fixed `GDK_SCALE=2`; a migration pinned
  Node in the shared mise config (it should be `node = "lts"`).
- bash stays the account's login shell and hands interactive shells to zsh: Omarchy scripts call
  `bash -c`/`bash -lc`, and `omarchy/bashrc` sets the environment that SSH, herdr and agents rely on.
- The zsh setup reproduces `omarchy-setup-zsh` instead of running it: that script overwrites bashrc.
- Alias clashes: this repo's aliases win over Omarchy's (e.g. `cx`), except `cd`, which stays Omarchy's `zd`.
- Ctrl-L doesn't clear the screen (Mac binding); use `cl`. No atuin: Ctrl-R is fzf history.
- Home Manager reads the flake from git: `git add` a new file before `boxdesk plan home` or `apply home`.
- systemd splits `Environment=` values on spaces: quote them in Nix (`"\"VAR=a b\""`).
- The Arch `obsidian` wrapper puts `~/.config/obsidian/user-flags.conf` before CLI arguments, so
  `obsidian <command>` fails; use `obsidian-cli` (`linux/bin/obsidian-cli`).
- Closing the `discord` workspace is pointless while `boxdesk-discord-workspace` runs: it reopens within
  about 10 s. Stop it until next login with `systemctl --user stop boxdesk-discord-workspace`.
- A Claude session that vanished from Herdr's agents was probably parked: `agents` closes sessions unused
  for 24 hours and keeps their tab and conversation; never brain, dotfiles, homelab, discord or a name in
  `~/src/homelab/boxdesk/agents-keep` (private, one a line). `agents list` shows them, `agents wake NAME`
  opens one. Log: `journalctl --user -u agents-park`. To stop it: `systemctl --user stop agents-park.timer`
  (until the next login).
- `/tmp` was memory here (systemd's default on Arch). `boxdesk apply pkgs` masks `tmp.mount`, so from the next
  boot it is on disk, and files there survive a reboot (gone after 10 days unused). Claude's scratch files go to
  `~/.cache/claude-tmp` (`CLAUDE_CODE_TMPDIR`, set by `linux/claude/setup`, 30 days), outside the system snapshots.
- Ghostty's full screen on Ctrl+Enter is off (`linux/ghostty/linux.conf`): Claude Code uses that key.
- A Logitech mouse can scroll far too fast on a Mac after switching back from boxdesk: over Bluetooth,
  `hid-logitech-hidpp` leaves the wheel in high-resolution mode. No fix chosen; power-cycling the mouse helps.
