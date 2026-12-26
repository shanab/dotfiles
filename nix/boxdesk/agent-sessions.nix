# The footprint of Claude sessions in Herdr: `agents` closes those nobody used for a day and wakes
# them again with their conversation (hosts/boxdesk/bin/agents: which are never closed, who may
# wake; the skill tells sessions how). Their scratch files live on disk, not in /tmp, which is
# memory: CLAUDE_CODE_TMPDIR in ~/.claude/settings.json, set by linux/claude/setup.
{ config, ... }:

let
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  link = path: config.lib.file.mkOutOfStoreSymlink "${dotfiles}/${path}";
in
{
  home.file.".local/bin/agents".source = link "hosts/boxdesk/bin/agents";
  home.file.".claude/skills/agents".source = link "linux/claude/skills/agents";

  # Same rule as /var/tmp: a file nobody touched for 30 days goes.
  systemd.user.tmpfiles.rules = [ "d %C/claude-tmp 0700 - - 30d" ];

  systemd.user.services.agents-park = {
    Unit = {
      Description = "agents: close Claude sessions unused for a day";
      OnFailure = [ "boxdesk-notify@%n.service" ];
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      ExecStart = "%h/.local/bin/agents park --idle";
      Environment = [ "PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin" ];
      TimeoutStartSec = "15min";
      Nice = 10;
      NoNewPrivileges = true;
    };
  };

  systemd.user.timers.agents-park = {
    Unit.Description = "agents: hourly look for Claude sessions unused for a day";
    Timer = {
      OnCalendar = "hourly";
      RandomizedDelaySec = "5m";
    };
    Install.WantedBy = [ "timers.target" ];
  };
}
