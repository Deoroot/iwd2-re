#!/usr/bin/env python3
"""Why a live run of OUR Debug build stopped ticking: the engine's own flags.

`frida_hang_bt.py` shows WHERE each thread is. When the main thread sits in its
message loop and the AI thread waits for m_eventTimer, nothing is deadlocked and
the stacks cannot say more: a flag is holding the engine. This reads the flags
twice, half a second apart, and the state of the window.

  m_bReInitializing 1   AsynchronousUpdate returns at its first test; only
                        Resume() clears it (WM_SIZE to 0x0, WM_ACTIVATEAPP, ...)
  field_1932 1          the engine is shutting down
  m_bEngineActive 0     no active engine screen
  stale 0/0             the main loop and the AI thread each wait for the other
  iconic=1              somebody minimised it: WM_SIZE pauses the engine, as the
                        original does (WndProc ignores that under AutoUI)
  nAUCounter growing    the engine IS ticking; look at the scenario instead

Addresses come from the linker map, offsets from the local compiler
(layout_offsets.py), so nothing here is copied by hand. Debug build only.

  python scripts/engine_state.py [pid]
"""
import ctypes
import re
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import frida

REPO = Path(__file__).resolve().parent.parent
MAP = REPO / "build" / "Debug" / "iwd2-re.map"
FIELDS = ["m_bEngineActive", "m_bReInitializing", "field_F8", "field_1932", "m_bAIStale",
          "m_bDisplayStale", "m_bInSynchronousUpdate", "m_bInAsynchronousUpdate",
          "field_1C4A", "nAUCounter", "field_BC", "pActiveEngine"]


BYTES = re.compile(r"\b(BOOLEAN|BYTE|bool|(un)?signed char|char)\b")


def offsets() -> tuple[dict[str, int], list[str]]:
    header = (REPO / "src" / "CChitin.h").read_text(encoding="latin-1")
    found, narrow = {}, []
    for name in FIELDS:
        match = re.search(r"/\*\s*([0-9A-Fa-f]+)\s*\*/([^;\n]*)\b" + name + r"\s*;", header)
        if match:
            found[name] = int(match.group(1), 16)
            if BYTES.search(match.group(2)):
                narrow.append(name)
    text = subprocess.run([sys.executable, str(REPO / "scripts" / "layout_offsets.py"), "CChitin"],
                          cwd=REPO, capture_output=True, encoding="utf-8", errors="replace").stdout
    for name, got in re.findall(r"^CChitin\s+(\w+)\s+comment \S+\s+compiled (0x[0-9a-f]+)", text, re.M):
        if name in found:
            found[name] = int(got, 16)
    return found, narrow


def rva(symbol: str) -> int:
    text = MAP.read_text(encoding="latin-1")
    base = int(re.search(r"Preferred load address is ([0-9a-f]+)", text, re.I).group(1), 16)
    return int(re.search(r"\s" + re.escape(symbol) + r"\s+([0-9a-f]{8})\s", text).group(1), 16) - base


def windows(pid: int) -> list[str]:
    user = ctypes.windll.user32
    foreground, rows = user.GetForegroundWindow(), []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(hwnd):
            title, kind, r = ctypes.create_unicode_buffer(128), ctypes.create_unicode_buffer(64), wintypes.RECT()
            user.GetWindowTextW(hwnd, title, 128)
            user.GetClassNameW(hwnd, kind, 64)
            user.GetClientRect(hwnd, ctypes.byref(r))
            rows.append(f"window {kind.value!r} {title.value!r} client {r.right}x{r.bottom} "
                        f"iconic={user.IsIconic(hwnd)} foreground={int(hwnd == foreground)} "
                        f"hung={user.IsHungAppWindow(hwnd)}")
        return True

    user.EnumWindows(each, 0)
    return rows


def main() -> int:
    target = sys.argv[1] if len(sys.argv) > 1 else "iwd2-re.exe"
    pid = int(target) if target.isdigit() else frida.get_local_device().get_process(target).pid
    print("\n".join(windows(pid)) or "no visible window", flush=True)
    where, narrow = offsets()
    session = frida.attach(pid)
    script = session.create_script("""
rpc.exports.read = function (chitin, minimised, fields, narrow) {
  const base = Process.mainModule.base, p = base.add(chitin).readPointer(), out = {};
  for (const k in fields) out[k] = narrow.includes(k) ? p.add(fields[k]).readU8() : p.add(fields[k]).readS32();
  out.byte_8FB950 = base.add(minimised).readU8();
  return out;
};""")
    script.load()
    args = (rva("?g_pChitin@@3PAVCChitin@@A"), rva("?byte_8FB950@CChitin@@2EA"), where, narrow)
    for turn in range(2):
        if turn:
            time.sleep(0.5)
        state = script.exports_sync.read(*args)
        print("engine " + " ".join(f"{k}={v:#x}" if k == "pActiveEngine" else f"{k}={v}"
                                   for k, v in state.items()))
    session.detach()
    return 0


if __name__ == "__main__":
    sys.exit(main())
