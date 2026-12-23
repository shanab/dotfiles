# The second brain on boxdesk: the Obsidian vault at ~/src/ai/brain (its own local git repo, not
# in this public repo), its `brain` CLI (Rust, built in the vault: .brain/cli), the global Claude
# Code files it provides, and the scheduled jobs that keep it current. Design: the vault's CLAUDE.md.
#
# The Claude Code hooks (SessionStart, SessionEnd, PreCompact -> `brain hook ...`) are merged into
# ~/.claude/settings.json by linux/claude/brain-hooks, which linux/claude/setup runs: Claude Code
# writes that file itself, so Home Manager can't own it.
{ config, ... }:

let
  home = config.home.homeDirectory;
  vault = "${home}/src/ai/brain";
  link = path: config.lib.file.mkOutOfStoreSymlink "${vault}/${path}";

  # Notifications: a Discord DM from the bot through boxdesk-notify (hosts/boxdesk/bin).
  notify = "${home}/.local/bin/boxdesk-notify";

  jobEnv = [
    "BRAIN_VAULT=${vault}"
    # Quoted: systemd splits an unquoted Environment= value on spaces.
    "\"BRAIN_NOTIFY_CMD=${notify}\""
    # brain, claude (Omarchy's agent-accounts wrapper), git, ssh
    "PATH=${home}/.local/bin:${home}/.local/state/omarchy/agent-accounts/bin:${home}/.cargo/bin:/usr/local/bin:/usr/bin"
  ];

  job = name: description: timeout: {
    Unit = {
      Description = "brain: ${description}";
      OnFailure = [ "brain-failed@%n.service" ];
      # A home-manager switch must never cut a run short.
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/brain job ${name}";
      Environment = jobEnv;
      TimeoutStartSec = timeout;
      Nice = 10;
    };
  };

  # Persistent: a run missed while boxdesk was off happens at the next boot.
  timer = description: onCalendar: {
    Unit.Description = "brain: ${description}";
    Timer = {
      OnCalendar = onCalendar;
      Persistent = true;
      RandomizedDelaySec = "5m";
    };
    Install.WantedBy = [ "timers.target" ];
  };
in
{
  # The CLI follows the vault's release build; `cargo build --release` there updates it.
  home.file.".local/bin/brain".source = link ".brain/cli/target/release/brain";

  # Global Claude Code files that point every session at the brain.
  home.file.".claude/CLAUDE.md".source = link ".brain/claude/CLAUDE.md";
  home.file.".claude/skills/brain".source = link ".brain/claude/skills/brain";
  home.file.".claude/skills/remember".source = link ".brain/claude/skills/remember";

  # Long enough for five long videos in a row; it does nothing when the playlist has nothing new.
  systemd.user.services.brain-pickup = job "pickup" "clip new playlist videos and prepare them for review" "2h";
  systemd.user.services.brain-nightly = job "nightly" "a last pickup and the digest" "3h";
  systemd.user.services.brain-weekly = job "weekly" "changelog and lint" "2h";
  systemd.user.services.brain-monthly = job "monthly" "retro: rule proposals from the month's sessions" "1h";
  systemd.user.services.brain-morning = job "morning" "notify when the inbox needs Ahmed or a job failed" "5m";

  # YouTube can't announce playlist changes, so look often. Not persistent: a missed look doesn't matter.
  systemd.user.timers.brain-pickup = {
    Unit.Description = "brain: every 15 minutes, new playlist videos";
    Timer = {
      OnCalendar = "*:0/15";
      RandomizedDelaySec = "1m";
    };
    Install.WantedBy = [ "timers.target" ];
  };
  systemd.user.timers.brain-nightly = timer "nightly at 02:30" "*-*-* 02:30";
  systemd.user.timers.brain-weekly = timer "weekly on Monday at 06:00" "Mon *-*-* 06:00";
  systemd.user.timers.brain-monthly = timer "monthly on the 1st at 07:00" "*-*-01 07:00";
  # Time to be agreed with Ahmed; change it here.
  systemd.user.timers.brain-morning = timer "morning summary at 07:00, before school drop-off" "*-*-* 07:00";

  # %i is the failed unit (from OnFailure=brain-failed@%n.service): jobs report their own errors,
  # so this fires only on crashes and timeouts.
  systemd.user.services."brain-failed@" = {
    Unit.Description = "brain: tell Ahmed that %i failed";
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/brain notify \"brain: %i failed\" \"systemd unit %i failed or timed out on boxdesk. See: journalctl --user -u %i\"";
      Environment = jobEnv;
      TimeoutStartSec = 90;
    };
  };
}
