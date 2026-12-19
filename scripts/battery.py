#!/usr/bin/env python3
"""Run a list of AutoUI scenarios on one save and compare them with a baseline.

  python scripts/battery.py                              # compare with the baseline
  python scripts/battery.py quick-spell-arm save-menu    # only these
  python scripts/battery.py --loop 20 power-attack-rank  # repeat until it breaks
  python scripts/battery.py --write NAME...              # record the bars (read them first)

Each scenario is one `native.py smoke --save-name ... --ui ... --until-verdict`.
A PASS is not enough: the state and the selected button of every `bar` step, and
the twelve slots behind it, must equal scripts/scenarios/baseline/<file>.json.
The runs stay in the background; they never need the desktop.

The JSONL, the smoke output and (for a stalled run) the stacks are kept per run
under tmp_battery/. Exit 0 when every scenario is CLEAN and matches.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from native import GUARD_LOG, HANG_LOG
from runtime_paths import REPO, python_executable, utf8_stdio

SCENARIOS = REPO / "scripts" / "scenarios"
BASELINE = SCENARIOS / "baseline" / "save07.json"
OUT = REPO / "tmp_battery"


def bars(path: Path) -> list[dict]:
    """Every `bar` step: state, selected, and the twelve slots."""
    result: list[dict] = []
    if not path.is_file():
        return result
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("op") == "bar":
            result.append({key: row.get(key) for key in
                           ("state", "selected", "customizeSlot", "pickerPage")} | {"slots": []})
        elif row.get("op") == "barslot" and result:
            result[-1]["slots"].append({key: value for key, value in row.items()
                                        if key not in ("step", "op", "slot", "control", "greyout")})
    return result


def compare(want: list[dict], got: list[dict]) -> list[str]:
    diffs = []
    if len(want) != len(got):
        diffs.append(f"{len(got)} bars, baseline has {len(want)}")
    for number, (w, g) in enumerate(zip(want, got), 1):
        for key in ("state", "selected", "customizeSlot", "pickerPage"):
            if w.get(key) != g.get(key):
                diffs.append(f"bar {number} {key}: {w.get(key)} -> {g.get(key)}")
        for slot, (a, b) in enumerate(zip(w["slots"], g["slots"])):
            for key in sorted(a.keys() | b.keys()):
                if a.get(key) != b.get(key):
                    diffs.append(f"bar {number} slot {slot} {key}: {a.get(key)} -> {b.get(key)}")
    return diffs


def run(name: str, save: str, entry: dict, args: argparse.Namespace, tag: str) -> tuple[str, str, Path]:
    result = OUT / f"{tag}.jsonl"
    result.unlink(missing_ok=True)
    command = [python_executable(), str(REPO / "scripts" / "native.py"), "smoke",
               "--save-name", entry.get("save", save),
               "--ui", str(SCENARIOS / f"{name}.txt"), "--ui-result", str(result),
               "--until-verdict", "--hold", str(entry.get("hold", 240)),
               "--timeout", str(args.timeout)]
    if entry.get("hit"):
        command += ["--hit", entry["hit"]]
    if args.exe:
        command += ["--exe", args.exe]
    proc = subprocess.run(command, cwd=REPO, capture_output=True, encoding="utf-8", errors="replace")
    output = proc.stdout + proc.stderr
    (OUT / f"{tag}.log").write_text(output, encoding="utf-8")
    found = re.findall(r"^RESULT: (.*)$", output, re.M)
    smoke_verdict = found[-1] if found else "HARNESS-ERROR"
    ui = "no-verdict"
    if result.is_file():
        match = re.search(r'"verdict":"(\w+)","steps":(\d+)', result.read_text(encoding="utf-8", errors="replace"))
        if match:
            # A path the game cannot open runs zero steps and still says PASS.
            ui = match.group(1) if int(match.group(2)) else "ZERO-STEPS"
    if HANG_LOG.is_file():
        shutil.copyfile(HANG_LOG, OUT / f"{tag}.hang.log")
    if "CRASH" in smoke_verdict and GUARD_LOG.is_file():
        shutil.copyfile(GUARD_LOG, OUT / f"{tag}.crash.log")
    return smoke_verdict, ui, result


def main() -> int:
    utf8_stdio()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenarios", nargs="*", help="names in scripts/scenarios (default: the whole baseline)")
    ap.add_argument("--baseline", type=Path, default=BASELINE)
    ap.add_argument("--save-name", help="save to load (default: the baseline's)")
    ap.add_argument("--write", action="store_true", help="record the bars of the CLEAN/PASS runs as the baseline")
    ap.add_argument("--loop", type=int, default=1, metavar="N",
                    help="repeat the list up to N times and stop at the first bad run")
    ap.add_argument("--gap", type=float, default=5.0,
                    help="seconds between runs; a launch too soon after a kill exits 0xCFFFFFFF")
    ap.add_argument("--timeout", type=float, default=120.0, help="seconds to wait for the world")
    ap.add_argument("--exe", help="another iwd2-re.exe (for example build/Release)")
    args = ap.parse_args()

    data = json.loads(args.baseline.read_text(encoding="utf-8")) if args.baseline.is_file() \
        else {"save": args.save_name, "scenarios": {}}
    save = args.save_name or data["save"]
    if not save:
        ap.error("--save-name is needed: there is no baseline to take it from")
    known = data["scenarios"]
    names = args.scenarios or list(known)
    missing = [name for name in names if not (SCENARIOS / f"{name}.txt").is_file()]
    if missing:
        ap.error("no such scenario: " + ", ".join(missing))
    OUT.mkdir(exist_ok=True)

    failed = 0
    first = True
    for turn in range(1, args.loop + 1):
        for name in names:
            if not first:
                time.sleep(args.gap)
            first = False
            tag = name if args.loop == 1 else f"{name}.{turn}"
            entry = known.get(name, {})
            started = time.monotonic()
            verdict, ui, path = run(name, save, entry, args, tag)
            got = bars(path)
            # Frames of an animated icon may differ; everything else is state.
            diffs = [] if args.write else \
                compare(entry["bars"], got) if "bars" in entry else ["not in the baseline"]
            good = verdict.startswith("CLEAN") and ui == "PASS" and not diffs
            failed += not good
            print(f"{'ok ' if good else 'BAD'} {tag:28} RESULT {verdict:14} ui {ui:10} "
                  f"bars {'/'.join(str(bar['selected']) for bar in got) or '-':34} "
                  f"{time.monotonic() - started:5.0f}s", flush=True)
            for diff in diffs[:20]:
                print("      " + diff, flush=True)
            if args.write and good:
                known[name] = entry | {"bars": got}
        if failed and args.loop > 1:
            print(f"stopped at turn {turn} of {args.loop}; see {OUT.name}/")
            break
    if args.write:
        data["save"] = data.get("save") or save
        args.baseline.parent.mkdir(parents=True, exist_ok=True)
        # One bar per line: a changed bar is one changed line in the diff.
        text = json.dumps(data, indent=1)
        args.baseline.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {args.baseline}")
    print(f"{failed} bad")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
