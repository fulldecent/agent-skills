#!/usr/bin/env python3
"""Bring a WireGuard tunnel up in its own network namespace, check it, run a
command inside it, or take it down.

Run with the project directory as the working directory. The config path is
read from WIREGUARD_CONF_FILE in the project .env. The namespace is
WIREGUARD_NETNS, default "vpn". The config holds a private key: it is never
printed.

The tunnel lives in a network namespace so the host keeps its own default
route. Only commands run inside the namespace leave through the tunnel.
"""

from __future__ import annotations

import ipaddress
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))
from project_env import optional, require  # noqa: E402

NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,15}$")


def die(message: str) -> None:
    sys.exit(message)


def run(args: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, **kwargs)


def root(args: list[str], **kwargs) -> subprocess.CompletedProcess:
    """Run a privileged command, through sudo when not already root."""
    if os.geteuid() != 0:
        args = ["sudo", "-n", *args]
    return run(args, **kwargs)


def root_ok(args: list[str]) -> bool:
    return root(args).returncode == 0


def invoking_user() -> tuple[int, int] | None:
    """The uid and gid to run commands as inside the namespace."""
    if os.geteuid() != 0:
        return None
    sudo_uid = os.environ.get("SUDO_UID")
    if sudo_uid is None:
        return None
    return int(sudo_uid), int(os.environ.get("SUDO_GID", sudo_uid))


class Tunnel:
    def __init__(self) -> None:
        self.conf = Path(require("WIREGUARD_CONF_FILE")).expanduser()
        self.netns = optional("WIREGUARD_NETNS") or "vpn"
        if not NAME_RE.match(self.netns):
            die("WIREGUARD_NETNS must be 1 to 15 letters, digits, '_', '.', or '-'")
        stem = self.conf.stem
        self.iface = stem if NAME_RE.match(stem) else "wg0"
        self.ns_dir = Path("/etc/netns") / self.netns

    # config

    def read_conf(self) -> str:
        try:
            return self.conf.read_text()
        except PermissionError:
            result = root(["cat", str(self.conf)])
            if result.returncode != 0:
                die(f"cannot read WIREGUARD_CONF_FILE: {result.stderr.strip()}")
            return result.stdout
        except FileNotFoundError:
            die("WIREGUARD_CONF_FILE is not a file")
        return ""

    def parse(self) -> dict:
        """Read the wg-quick keys that wg setconf does not take."""
        found: dict[str, list[str]] = {"address": [], "dns": [], "allowedips": [], "mtu": []}
        section = ""
        for raw in self.read_conf().splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().lower()
                continue
            if "=" not in line:
                continue
            key, value = (part.strip() for part in line.split("=", 1))
            key = key.lower()
            items = [item.strip() for item in value.split(",") if item.strip()]
            if section == "interface" and key in ("address", "dns", "mtu"):
                found[key].extend(items)
            elif section == "peer" and key == "allowedips":
                found["allowedips"].extend(items)
        if not found["address"]:
            die("the config has no Address in [Interface]")
        return found

    def stripped_conf(self) -> str:
        """wg setconf input: the config without wg-quick keys. Never printed."""
        result = root(["wg-quick", "strip", str(self.conf.resolve())])
        if result.returncode != 0:
            die(f"wg-quick strip failed: {result.stderr.strip()}")
        return result.stdout

    # state

    def netns_exists(self) -> bool:
        result = root(["ip", "netns", "list"])
        names = [line.split()[0] for line in result.stdout.splitlines() if line.strip()]
        return self.netns in names

    def ns(self, *args: str) -> subprocess.CompletedProcess:
        return root(["ip", "netns", "exec", self.netns, *args])

    def iface_in_netns(self) -> bool:
        return self.netns_exists() and self.ns("ip", "link", "show", "dev", self.iface).returncode == 0

    def handshake(self) -> int:
        result = self.ns("wg", "show", self.iface, "latest-handshakes")
        stamps = [int(line.split()[1]) for line in result.stdout.splitlines() if len(line.split()) == 2]
        return max(stamps) if stamps else 0

    def require_tools(self) -> None:
        missing = [tool for tool in ("ip", "wg", "wg-quick", "curl") if shutil.which(tool) is None]
        if missing:
            die("missing " + ", ".join(missing))
        if os.geteuid() != 0 and not root_ok(["true"]):
            die("need root or passwordless sudo")


def public_ip(prefix: list[str]) -> dict | None:
    result = run([*prefix, "curl", "-s", "-m", "20", "https://ipinfo.io"])
    try:
        data = json.loads(result.stdout)
    except ValueError:
        return None
    return data if isinstance(data, dict) and data.get("ip") else None


def ip_line(label: str, data: dict | None) -> str:
    if data is None:
        return f"{label} unreachable"
    parts = [data.get("ip", ""), data.get("city", ""), data.get("org", "")]
    return f"{label} " + " ".join(part for part in parts if part)


def up(tunnel: Tunnel) -> int:
    tunnel.require_tools()
    if tunnel.iface_in_netns():
        print(f"{tunnel.iface} already up in netns {tunnel.netns}")
        return 0
    settings = tunnel.parse()
    stripped = tunnel.stripped_conf()

    if root(["ip", "link", "show", "dev", tunnel.iface]).returncode == 0:
        die(f"{tunnel.iface} already exists outside netns {tunnel.netns}; not touching it")
    if not tunnel.netns_exists() and root(["ip", "netns", "add", tunnel.netns]).returncode != 0:
        die(f"cannot create netns {tunnel.netns}")

    # Create the link in the host namespace so its UDP socket keeps the host
    # route to the endpoint, then move it into the namespace.
    created = root(["ip", "link", "add", tunnel.iface, "type", "wireguard"])
    if created.returncode != 0:
        die(f"cannot create {tunnel.iface}: {created.stderr.strip()}")

    def fail(message: str) -> None:
        root(["ip", "link", "del", tunnel.iface])
        root(["ip", "-n", tunnel.netns, "link", "del", tunnel.iface])
        die(message)

    fd, temp = tempfile.mkstemp(prefix="wg-", suffix=".conf")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(stripped)
        configured = root(["wg", "setconf", tunnel.iface, temp])
    finally:
        os.unlink(temp)
    if configured.returncode != 0:
        fail(f"wg setconf failed: {configured.stderr.strip()}")

    moved = root(["ip", "link", "set", tunnel.iface, "netns", tunnel.netns])
    if moved.returncode != 0:
        fail(f"cannot move {tunnel.iface} into netns {tunnel.netns}: {moved.stderr.strip()}")

    for address in settings["address"]:
        added = root(["ip", "-n", tunnel.netns, "address", "add", address, "dev", tunnel.iface])
        if added.returncode != 0:
            fail(f"cannot add address: {added.stderr.strip()}")
    if settings["mtu"]:
        root(["ip", "-n", tunnel.netns, "link", "set", tunnel.iface, "mtu", settings["mtu"][0]])
    root(["ip", "-n", tunnel.netns, "link", "set", "lo", "up"])
    brought = root(["ip", "-n", tunnel.netns, "link", "set", tunnel.iface, "up"])
    if brought.returncode != 0:
        fail(f"cannot bring {tunnel.iface} up: {brought.stderr.strip()}")

    has_v6_address = any(":" in address for address in settings["address"])
    for allowed in settings["allowedips"]:
        try:
            network = ipaddress.ip_network(allowed, strict=False)
        except ValueError:
            fail(f"bad AllowedIPs entry {allowed}")
        if network.version == 6 and not has_v6_address:
            continue
        family = ["-6"] if network.version == 6 else ["-4"]
        target = "default" if network.prefixlen == 0 else str(network)
        routed = root(["ip", *family, "-n", tunnel.netns, "route", "replace", target, "dev", tunnel.iface])
        if routed.returncode != 0:
            fail(f"cannot route {allowed}: {routed.stderr.strip()}")

    if settings["dns"]:
        lines = []
        for entry in settings["dns"]:
            try:
                ipaddress.ip_address(entry)
                lines.append(f"nameserver {entry}")
            except ValueError:
                lines.append(f"search {entry}")
        root(["mkdir", "-p", str(tunnel.ns_dir)])
        written = root(["tee", str(tunnel.ns_dir / "resolv.conf")], input="\n".join(lines) + "\n")
        if written.returncode != 0:
            fail(f"cannot write resolv.conf: {written.stderr.strip()}")

    print(f"{tunnel.iface} up in netns {tunnel.netns}")
    return 0


def check(tunnel: Tunnel) -> int:
    tunnel.require_tools()
    direct = public_ip([])
    print(ip_line("direct", direct))
    if not tunnel.iface_in_netns():
        print(f"{tunnel.iface} down in netns {tunnel.netns}")
        return 1

    stamp = tunnel.handshake()
    for _ in range(10):
        if stamp:
            break
        tunnel.ns("curl", "-s", "-m", "5", "-o", "/dev/null", "https://ipinfo.io")
        time.sleep(1)
        stamp = tunnel.handshake()
    if stamp:
        print(f"handshake {int(time.time()) - stamp} seconds ago")
    else:
        print("handshake none")

    inside = public_ip(["sudo", "-n", "ip", "netns", "exec", tunnel.netns] if os.geteuid() != 0
                       else ["ip", "netns", "exec", tunnel.netns])
    print(ip_line("tunnel", inside))
    if not stamp or inside is None or direct is None:
        return 1
    if inside["ip"] == direct["ip"]:
        print("public IP unchanged")
        return 1
    print("public IP changed")
    return 0


def execute(tunnel: Tunnel, command: list[str]) -> int:
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        die("usage: wireguard.py exec -- COMMAND [ARG ...]")
    if not tunnel.iface_in_netns():
        die(f"{tunnel.iface} is down in netns {tunnel.netns}; run up first")
    prefix = ["ip", "netns", "exec", tunnel.netns]
    creds = invoking_user()
    if os.geteuid() != 0:
        prefix = ["sudo", "-n", *prefix]
        uid, gid = os.getuid(), os.getgid()
        prefix += ["setpriv", f"--reuid={uid}", f"--regid={gid}", "--init-groups"]
    elif creds is not None:
        prefix += ["setpriv", f"--reuid={creds[0]}", f"--regid={creds[1]}", "--init-groups"]
    return subprocess.run([*prefix, *command]).returncode


def down(tunnel: Tunnel) -> int:
    if not tunnel.netns_exists():
        print(f"netns {tunnel.netns} down")
        return 0
    # Deleting the namespace deletes the interface inside it.
    removed = root(["ip", "netns", "del", tunnel.netns])
    if removed.returncode != 0:
        die(f"cannot delete netns {tunnel.netns}: {removed.stderr.strip()}")
    if root(["test", "-e", str(tunnel.ns_dir / "resolv.conf")]).returncode == 0:
        root(["rm", "-f", str(tunnel.ns_dir / "resolv.conf")])
        root(["rmdir", str(tunnel.ns_dir)])
    print(f"netns {tunnel.netns} down")
    return 0


def main() -> int:
    actions = {"up": up, "check": check, "down": down}
    if len(sys.argv) < 2 or sys.argv[1] not in (*actions, "exec"):
        die("usage: wireguard.py up | check | exec -- COMMAND [ARG ...] | down")
    tunnel = Tunnel()
    if sys.argv[1] == "exec":
        return execute(tunnel, sys.argv[2:])
    return actions[sys.argv[1]](tunnel)


if __name__ == "__main__":
    sys.exit(main())
