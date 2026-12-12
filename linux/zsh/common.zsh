# Interactive zsh on every Linux machine (boxai, boxdesk): the aliases, functions and keys
# from the Mac's ../../zsh/.zshrc, without the work and Homebrew parts. Each host's zshrc
# sources this last, so these win over the host's defaults (Omarchy's on boxdesk).

# Autosuggestions keys (the plugin is loaded by the host's zshrc)
bindkey '^w' autosuggest-execute
bindkey '^e' autosuggest-accept
bindkey '^u' autosuggest-toggle
bindkey '^L' vi-forward-word
bindkey '^k' up-line-or-search
bindkey '^j' down-line-or-search

# Aliases - general
alias la=tree
alias cat=bat
alias cl='clear'
alias v='nvim'

# Aliases - git
alias gc="git commit -m"
alias gca="git commit -a -m"
alias gp="git push origin HEAD"
alias gpu="git pull origin"
alias gst="git status"
alias glog="git log --graph --topo-order --pretty='%w(100,0,6)%C(yellow)%h%C(bold)%C(black)%d %C(cyan)%ar %C(green)%an%n%C(bold)%C(white)%s %N' --abbrev-commit"
alias gdiff="git diff"
alias gco="git checkout"
alias gb='git branch'
alias gba='git branch -a'
alias gadd='git add'
alias ga='git add -p'
alias gcoall='git checkout -- .'
alias gr='git remote'
alias gre='git reset'

# Aliases - dirs
alias ..="cd .."
alias ...="cd ../.."
alias ....="cd ../../.."

# Aliases - eza
alias l="eza -l --icons --git -a"
alias lt="eza --tree --level=2 --long --icons --git"
alias ltree="eza --tree --level=2 --icons --git"

# FZF
export FZF_DEFAULT_COMMAND='fd --type f --hidden --follow'

# Navigation. An alias of the same name would be expanded inside the definition
# (Omarchy's cx starts Claude), so drop any first.
unalias cx fcd fv 2>/dev/null
cx() { cd "$@" && l; }
fcd() { cd "$(find . -type d -not -path '*/.*' | fzf)" && l; }
fv() { nvim "$(find . -type f -not -path '*/.*' | fzf)"; }

# direnv (Home Manager, nix/common.nix)
eval "$(direnv hook zsh)"
