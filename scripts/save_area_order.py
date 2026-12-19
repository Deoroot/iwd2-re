#!/usr/bin/env python3
"""Compare the objects two saves wrote for one area: which, and in what order.

  python scripts/save_area_order.py AR1000 "000000007-Staircase Transition" \\
      "000000014-S57 AR5200 Monastery" "000000017-S59 Marshal Test"

Each later save is compared with the first. CGameArea::Marshal (0x471630) walks
its lists from the tail, so one load and save reverses every list: `reversed` is
what the original writes. `permuted` is expected for creatures and triggers,
which are gathered from more than one list.
"""
import argparse
import struct
import sys
import zlib
from pathlib import Path

from runtime_paths import game_directory

# list: (offset of the table offset, of the count, count is a WORD, record size)
LISTS = {"creatures": (0x00, 0x04, True, 0x110), "triggers": (0x08, 0x06, True, 0xC4),
         "containers": (0x1C, 0x20, True, 0xC0), "sounds": (0x30, 0x2E, True, 0xD4),
         "doors": (0x54, 0x50, False, 0xC8), "statics": (0x5C, 0x58, False, 0x4C)}
OFFSETS = 8 + 0x5C  # signature + CAreaFileHeader


def area(save: Path, name: str) -> dict:
    data = (save / "ICEWIND2.SAV").read_bytes()
    at = 8
    while at < len(data):
        length, = struct.unpack_from("<I", data, at)
        entry = data[at + 4:at + 4 + length].rstrip(b"\0").decode("latin1").upper()
        at += 4 + length
        _, packed = struct.unpack_from("<II", data, at)
        at += 8
        if entry == name.upper() + ".ARE":
            are = zlib.decompress(data[at:at + packed])
            break
        at += packed
    else:
        raise SystemExit(f"{save.name}: no {name}.ARE")
    result = {}
    for kind, (where, count, word, size) in LISTS.items():
        first, = struct.unpack_from("<I", are, OFFSETS + where)
        total, = struct.unpack_from("<H" if word else "<I", are, OFFSETS + count)
        result[kind] = [are[first + i * size:first + i * size + 32].split(b"\0")[0] for i in range(total)]
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("area")
    ap.add_argument("saves", nargs="+", help="MPSave folder names; the first is the reference")
    ap.add_argument("--root", type=Path, default=game_directory() / "MPSave")
    args = ap.parse_args()
    base = area(args.root / args.saves[0], args.area)
    for save in args.saves[1:]:
        got = area(args.root / save, args.area)
        words = []
        for kind, want in base.items():
            have = got[kind]
            words.append(kind + "=" + ("same" if have == want else "reversed" if have == want[::-1]
                         else "permuted" if sorted(have) == sorted(want) else f"different({len(want)}->{len(have)})"))
        print(f"{save}: " + " ".join(words))
    return 0


if __name__ == "__main__":
    sys.exit(main())
