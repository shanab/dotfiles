# The post-commit hook of boxdesk's working copies of the private repos (homelab
# docs/private-repos-backup-spec.md, section 4.2; moved from boxai, consolidation spec
# decision 3): each commit on a branch that tracks origin goes to its hub in ~/git (bare repos on
# the same disk; the off-site backup is the real second copy). The hook is
# hosts/boxdesk/git/post-commit, linked into ~/src/<repo>/.git/hooks by every
# `boxdesk apply home`, so an edit to it takes effect at once. A working copy that doesn't exist
# is skipped. A different hook file found there is kept as post-commit.hm-backup.
{
  config,
  lib,
  pkgs,
  ...
}:

let
  home = config.home.homeDirectory;
  hook = lib.escapeShellArg "${home}/src/dotfiles/hosts/boxdesk/git/post-commit";
  repos = [
    "homelab"
    "money" # ~/src/money; its hub keeps the name finance-tracker.git
  ];
  link = repo: ''
    git_dir=${lib.escapeShellArg "${home}/src/${repo}/.git"}
    if [ -d "$git_dir" ]; then
      target="$git_dir/hooks/post-commit"
      if [ -f "$target" ] && [ ! -L "$target" ] && ! ${pkgs.diffutils}/bin/cmp -s "$target" ${hook}; then
        run mv "$target" "$target.hm-backup"
      fi
      run mkdir -p "$git_dir/hooks"
      run ln -sfn ${hook} "$target"
    fi
  '';
in
{
  home.activation.hubHooks = lib.hm.dag.entryAfter [ "writeBoundary" ] (
    lib.concatMapStrings link repos
  );
}
