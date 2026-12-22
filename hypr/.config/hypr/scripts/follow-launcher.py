#!/usr/bin/env python3
"""Keep windows on the workspace of the terminal that launched them.

Hyprland always maps new windows on the *active* workspace. When Claude Code
runs in a kitty on workspace 3 and you are looking at workspace 1, the
browser / jadx-gui / Ghidra windows its tools open land on workspace 1.

This listens on Hyprland's event socket. For each new window it walks the
window's process ancestry; if an ancestor is a kitty window whose title matches
TERMINAL_TITLE (the Claude Code kitty, see swallow_exception_regex in
hyprland.lua), the new window is moved, without stealing focus, to that kitty's
workspace.
"""
import json
import os
import re
import socket
import subprocess
import time

TERMINAL_CLASS = re.compile(r"kitty")
TERMINAL_TITLE = re.compile(r"claude.*")
# After moving a window, apps like Chromium may still request activation, and
# misc:focus_on_activate would drag you to that workspace. For this many
# seconds, if the moved window grabs focus, jump back to where you were.
GUARD_SECONDS = 3.0

# address -> (workspace id you were on, deadline)
guards = {}


def hyprctl(*args):
    return subprocess.run(["hyprctl", *args], capture_output=True, text=True).stdout


def clients():
    try:
        return json.loads(hyprctl("-j", "clients"))
    except json.JSONDecodeError:
        return []


def ancestors(pid):
    seen = []
    for _ in range(30):
        try:
            with open(f"/proc/{pid}/stat") as f:
                # comm may contain spaces/parens: ppid is the 2nd field after the last ')'
                pid = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
        if pid <= 1:
            break
        seen.append(pid)
    return seen


def handle_open(addr):
    addr = "0x" + addr
    # The client list can lag the event slightly; retry briefly.
    for _ in range(10):
        cs = clients()
        new = next((c for c in cs if c["address"] == addr), None)
        if new and new.get("pid", -1) > 0:
            break
        time.sleep(0.05)
    else:
        return
    if TERMINAL_CLASS.fullmatch(new["class"] or ""):
        return
    by_pid = {}
    for c in cs:
        if c["address"] != addr and c.get("pid", -1) > 0:
            by_pid.setdefault(c["pid"], []).append(c)
    for pid in ancestors(new["pid"]):
        for term in by_pid.get(pid, []):
            if TERMINAL_CLASS.fullmatch(term["class"] or "") and TERMINAL_TITLE.fullmatch(term["title"] or ""):
                ws = term["workspace"]["id"]
                if ws != new["workspace"]["id"] and ws > 0:
                    origin = new["workspace"]["id"]
                    # Lua-config Hyprland: dispatch takes a Lua expression
                    hyprctl("dispatch", f'hl.dsp.window.move({{ workspace = {ws}, follow = false, window = "address:{addr}" }})')
                    guards[addr] = (origin, time.monotonic() + GUARD_SECONDS)
                return


def handle_active(addr):
    addr = "0x" + addr
    now = time.monotonic()
    for a in [a for a, (_, dl) in guards.items() if dl < now]:
        del guards[a]
    if addr in guards:
        origin, _ = guards[addr]
        try:
            current = json.loads(hyprctl("-j", "activeworkspace"))["id"]
        except (json.JSONDecodeError, KeyError):
            return
        if current != origin:
            hyprctl("dispatch", f"hl.dsp.focus({{ workspace = {origin} }})")


def main():
    sig = os.environ["HYPRLAND_INSTANCE_SIGNATURE"]
    path = f"{os.environ['XDG_RUNTIME_DIR']}/hypr/{sig}/.socket2.sock"
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(path)
    buf = b""
    while True:
        data = sock.recv(4096)
        if not data:
            break
        buf += data
        *lines, buf = buf.split(b"\n")
        for line in lines:
            event, _, payload = line.decode(errors="replace").partition(">>")
            if event == "openwindow":
                try:
                    handle_open(payload.split(",", 1)[0])
                except Exception:
                    pass
            elif event == "activewindowv2" and guards:
                try:
                    handle_active(payload.strip())
                except Exception:
                    pass


if __name__ == "__main__":
    main()
