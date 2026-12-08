"""Download current element sets from CelesTrak for a real-catalog screen.

    python scripts/fetch_tles.py                 # active satellites + four debris clouds -> data/leo.tle
    ORBITAL_TLE=data/leo.tle uvicorn server:app --port 8002

Only LEO objects (mean motion above 11.25 rev/day, perigee above 200 km) are kept. CelesTrak asks
clients not to poll a group more than once every two hours; this script makes one request per group.
"""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

GROUPS = ["active", "cosmos-1408-debris", "fengyun-1c-debris", "iridium-33-debris", "cosmos-2251-debris"]
URL = "https://celestrak.org/NORAD/elements/gp.php?GROUP={}&FORMAT=tle"


def fetch(group: str) -> list[str]:
    req = urllib.request.Request(URL.format(group), headers={"User-Agent": "orbital-conjunction-screen"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode().splitlines()


def leo(lines: list[str]) -> list[str]:
    out = []
    for k in range(0, len(lines) - 2, 3):
        name, l1, l2 = lines[k], lines[k + 1], lines[k + 2]
        if not (l1.startswith("1 ") and l2.startswith("2 ")):
            continue
        n, e = float(l2[52:63]), float("0." + l2[26:33])
        a = (398600.4418 / (n * 2 * 3.141592653589793 / 86400) ** 2) ** (1 / 3)
        if n > 11.25 and a * (1 - e) > 6378.137 + 200:
            out += [name, l1, l2]
    return out


def main(out: str = "data/leo.tle"):
    seen, lines = set(), []
    for g in GROUPS:
        sat = leo(fetch(g))
        for k in range(0, len(sat), 3):
            norad = sat[k + 1][2:7]
            if norad not in seen:
                seen.add(norad)
                lines += sat[k:k + 3]
        print(f"{g:>22}: {len(sat) // 3} LEO objects")
    Path(out).parent.mkdir(exist_ok=True)
    Path(out).write_text("\n".join(lines) + "\n")
    print(f"wrote {len(lines) // 3} objects to {out}")


if __name__ == "__main__":
    main(*sys.argv[1:])
