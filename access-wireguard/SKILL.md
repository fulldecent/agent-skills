---
name: access-wireguard
description: >
  Send traffic through the WireGuard tunnel named by WIREGUARD_CONF_FILE in
  the project .env. The tunnel runs in its own network namespace, so the host
  keeps its normal connection. Confirm the public IP changed with ipinfo.io.
  Use for WireGuard, a .conf tunnel file, a VPN exit IP, or /access-wireguard.
---

# WireGuard access

Keys are in [ENV.md](../ENV.md). Load `WIREGUARD_CONF_FILE` from the project `.env`. The value is a path to a `wg-quick` config, usually mode 600. `WIREGUARD_NETNS` is optional and names the network namespace. The default is `vpn`.

The config holds a private key. Do not print it, copy it into chat, logs, or git, or commit the config file.

## Requirements

- Linux with the `wireguard` kernel module
- `wireguard-tools` (`wg`, `wg-quick`), `iproute2` (`ip`), and `curl`
- root, or passwordless `sudo`

## Namespace, not the whole host

A full-tunnel config routes `0.0.0.0/0` and `::/0` through the peer. Running `wg-quick up` on the host replaces the host default route and can cut off the agent's own connection. The scripts put the tunnel in a network namespace instead. The host keeps its route. Only a command run inside the namespace leaves through the tunnel.

On a machine where the whole host should use the tunnel, and losing the current connection is acceptable, `sudo wg-quick up "$WIREGUARD_CONF_FILE"` is the alternative.

## Scripts

Run `scripts/wireguard.py` beside this skill by absolute path, with the project directory as the working directory.

| Command | Does |
| --- | --- |
| `wireguard.py up` | Create the namespace and tunnel. Already up is not an error. |
| `wireguard.py check` | Print the handshake age and the public IP outside and inside the tunnel. |
| `wireguard.py exec -- COMMAND [ARG ...]` | Run one command inside the namespace, as the calling user. |
| `wireguard.py down` | Delete the namespace and its tunnel. Already down is not an error. |

### Lifecycle

1. `up` once. It is a prerequisite for `exec` and `check`. Run it again any time. It does nothing when the tunnel is already up, so a script can always start with `up`.
2. `exec` as many times as needed. Each call reuses the running tunnel. `exec` never starts the tunnel. When the tunnel is down, `exec` exits 1 with `<iface> is down in netns <namespace>; run up first` and does not run the command, so the command never leaves over the host connection.
3. `down` when finished. The tunnel otherwise lasts until a reboot.

```sh
SKILL="$HOME/.agents/skills/access-wireguard"
python3 "$SKILL/scripts/wireguard.py" up
python3 "$SKILL/scripts/wireguard.py" exec -- curl -s https://ipinfo.io
python3 "$SKILL/scripts/wireguard.py" exec -- python3 fetch.py --out data.json
python3 "$SKILL/scripts/wireguard.py" down
```

`exec` runs the command in the current working directory, as the calling user, and returns the command's exit code. Put `--` before the command. Without the script, `sudo ip netns exec vpn sudo -u "$USER" curl -s https://ipinfo.io` does the same for the default namespace, with no down check.

`up` runs `wg-quick strip` on the config, creates the WireGuard link in the host namespace, applies the stripped config, and moves the link into the namespace. It then adds every `Address`, including IPv6, brings the link up, routes every `AllowedIPs` entry through it, and writes every `DNS` entry to `/etc/netns/<namespace>/resolv.conf`. The interface name is the config file name without `.conf`, or `wg0` when that name is not valid.

`PreUp`, `PostUp`, `PreDown`, `PostDown`, `Table`, and `FwMark` are not applied. The namespace has no other route, so policy routing is not needed.

## Check

`check` prints:

```
direct 203.0.113.10 Example City AS64500 Example Network
handshake 3 seconds ago
tunnel 198.51.100.20 Other City AS64501 Other Network
public IP changed
```

Exit 0 means a handshake happened and the tunnel IP differs from the direct IP. `handshake none`, `tunnel unreachable`, or `public IP unchanged` exit 1. A split-tunnel config that does not route `ipinfo.io` reports `public IP unchanged`.

