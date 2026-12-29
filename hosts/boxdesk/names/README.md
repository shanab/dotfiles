# Names of their own in Tailscale

Diwan and Desk each have a name in Tailscale (`https://diwan.<tailnet>`, `https://desk.<tailnet>`)
instead of boxdesk's name with a port. Tailscale gives a name to a machine, and a machine is one
`tailscaled`, so each page gets a small one of its own (about 20 MB) beside boxdesk's.

    phone -> tailnet-name@desk (tailscaled) -> /run/tailnet-page/desk.sock -> tailnet-page@desk -> 127.0.0.1:3130

- **Switch on:** `boxdesk apply pkgs`, then `sudo boxdesk-names`. It shows a sign-in link for each name; the
  owner opens it once. `sudo boxdesk-names check` tests, `sudo boxdesk-names off` switches off.
- **Another page:** add `NAME.conf` with its `PORT`, bump `pkgrel` in `../pacman/shanab-boxdesk/PKGBUILD`, and do the same.
- **Tailscale's access rules must let the owner's devices in** (Access controls, port 443 only). A new name is in no rule, and without
  one everything to it is refused: `boxdesk-names` then says that the page doesn't answer.
- **The page must know its new address**: Diwan's gateway and Desk refuse every other one. Over a socket file Tailscale sends
  `Host: localhost` and puts the name in `X-Forwarded-Host`, so that is what the page has to check, and only on a connection that
  is known to be Tailscale's.

## Why the detour over a socket file
A `tailscaled` without a network card of its own passes *every* port that a device asks for on to 127.0.0.1. All
local pages of boxdesk would be open to the tailnet. Worse: it runs as root, and Desk takes a connection from
root for Tailscale's and believes who it says is asking, so any program could say that it is the phone.

So systemd keeps it away from this machine's own address (`IPAddressDeny=localhost`), and its one page comes
over a socket file that only root can open. `boxdesk-names` tries the lock before it switches anything on, tries
the other ports from outside afterwards, and switches a name off again if one answers.

Not used: Tailscale Services. They need a machine that belongs to a tag instead of the owner, and then Desk could no
longer tell that boxdesk is the owner's.
