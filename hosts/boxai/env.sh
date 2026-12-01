# boxai: PATH and environment for every shell (bash, sh, zsh) and for the agents that
# boxai-agents-start starts. POSIX sh. Home Manager links it to ~/.config/shell/env.sh.
#
# Order on PATH: ~/.local/bin (claude, hc, the boxai scripts), mise's shims (gh, hey, node,
# uv, agent tools), Home Manager's profile, then the system. `boxai status` lists any tool
# that more than one of them provides.

# The two scripts below read unset variables; callers may run with `set -u`.
case $- in *u*) _boxai_env_u=1; set +u ;; *) _boxai_env_u= ;; esac

# Nix, installed by nix-installer without touching shell profiles
if [ -r /nix/var/nix/profiles/default/etc/profile.d/nix-daemon.sh ]; then
  . /nix/var/nix/profiles/default/etc/profile.d/nix-daemon.sh
fi
# Home Manager's session variables
if [ -r "$HOME/.nix-profile/etc/profile.d/hm-session-vars.sh" ]; then
  . "$HOME/.nix-profile/etc/profile.d/hm-session-vars.sh"
fi

[ -n "$_boxai_env_u" ] && set -u
unset _boxai_env_u

export BUN_INSTALL="$HOME/.bun"
for dir in "$BUN_INSTALL/bin" "$HOME/.local/share/mise/shims" "$HOME/.local/bin"; do
  case ":$PATH:" in
    *":$dir:"*) ;;
    *) PATH="$dir:$PATH" ;;
  esac
done
unset dir
export PATH
