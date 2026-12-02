# boxai: Ubuntu 24.04 VM for personal AI agents. Home Manager on top of the apt base in
# hosts/boxai/apt.txt. Omarchy provides most of these tools on boxdesk, so they live here.
# Private values (home addresses) stay out of this public repo: `boxai apply private`
# renders hosts/boxai/{claude,ssh}/*.tmpl with them. See hosts/boxai/README.md.
{ config, pkgs, ... }:

let
  dotfiles = "${config.home.homeDirectory}/src/dotfiles";
  # Writable link into the checkout, so every edit shows up in `git diff`.
  link = path: config.lib.file.mkOutOfStoreSymlink "${dotfiles}/${path}";
in
{
  imports = [ ./boxai/herdr.nix ./boxai/finance.nix ./boxai/backup.nix ./boxai/git.nix ./boxai/discord.nix ./boxai/voice.nix ./boxai/unlock.nix ];

  # Ubuntu ships shared-mime-info; one owner per tool.
  xdg.mime.enable = false;

  home.packages = with pkgs; [
    # What Omarchy ships on boxdesk
    fd
    fzf
    bat
    eza
    zoxide
    btop
    starship
    neovim
    lazygit
    sqlite # finance-tracker's database
    poppler-utils # pdftotext, for the Discord butler's attachments
    # The shell from the Mac and the CDD (linux/zsh)
    atuin
    zsh-autosuggestions
    # Headless browser for playwright-cli and chrome-devtools
    chromium
  ];

  home.file = {
    # zsh reads ~/.config/zsh (ZDOTDIR) after this
    ".zshenv".source = link "linux/zsh/zshenv";
    ".bashrc".source = link "hosts/boxai/bashrc";
    ".profile".source = link "hosts/boxai/profile";
    # The agent interface and the scripts boxai's services run
    ".local/bin/boxai".source = link "hosts/boxai/bin/boxai";
    ".local/bin/boxai-agents-start".source = link "hosts/boxai/bin/boxai-agents-start";
    ".local/bin/hey-login".source = link "hosts/boxai/bin/hey-login";
    # Claude Code: HEY reads and drafts run, sends ask (registered in the managed policy)
    ".claude/hooks/hey-guard.py".source = link "linux/claude/hooks/hey-guard.py";
  };

  xdg.configFile = {
    "shell/env.sh".source = link "hosts/boxai/env.sh";
    "zsh/.zshrc".source = link "linux/zsh/zshrc";
    "starship/starship.toml".source = link "starship/starship.toml";
    "atuin/config.toml".source = link "atuin/config.toml";
    "nvim".source = link "nvim";
    "git/config".source = link "hosts/boxai/gitconfig";
    # mise: boxai's own tools win; the agent tools are shared with boxdesk
    "mise/config.toml".source = link "hosts/boxai/mise.toml";
    "mise/conf.d/agent-tools.toml".source = link "linux/mise/config.toml";
  };

  # Downloads (HEY attachments on their way to Google Drive and the like): a Claude working
  # directory (managed policy), emptied of files older than 30 days.
  systemd.user.tmpfiles.rules = [ "d %h/Downloads 0700 - - 30d" ];

  # herdr-core, Claude Remote Control (`rc`) and the Discord butler (`discord`).
  systemd.user.services.boxai-agents = {
    Unit = {
      Description = "herdr-core and the Claude terminals rc and discord (boxai)";
      # A switch must never restart the agents: that would drop phone sessions.
      X-RestartIfChanged = false;
    };
    Service = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = "%h/.local/bin/boxai-agents-start";
      TimeoutStartSec = 300;
    };
    Install.WantedBy = [ "default.target" ];
  };
}
