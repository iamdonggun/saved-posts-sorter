#!/usr/bin/env python3
"""Turn the KOSTAT 2018 municipality TopoJSON into data/geo/kr_districts.json.

Source: https://github.com/southkorea/southkorea-maps
        kostat/2018/json/skorea-municipalities-2018-topo-simple.json
        at commit fe65e05e549d04083e52f380a7e9166a8ea0a01e (fetched 2026-12-06)
        README, License section: "KOSTAT: Free to share or remix." (no root LICENSE file)

  python build_geo.py skorea-municipalities-2018-topo-simple.json
"""
import json
import re
import sys
from pathlib import Path

METRO = {"21": "부산", "22": "대구", "23": "인천", "24": "광주", "25": "대전", "26": "울산", "29": "세종", "39": "제주"}


def label(code: str, name: str) -> str:
    if code.startswith("11"):
        return name
    if code[:2] in METRO:
        return METRO[code[:2]]
    if name.startswith("고양시일산"):
        return "일산"
    if code.startswith("31") and name == "광주시":
        return "광주(경기)"
    m = re.match(r"([가-힣]+?)시[가-힣]+구$", name)
    if m:
        return m.group(1)
    return re.sub(r"(시|군)$", "", name)


def main() -> None:
    topo = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    (sx, sy), (tx, ty) = topo["transform"]["scale"], topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx
            y += dy
            pts.append([round(x * sx + tx, 5), round(y * sy + ty, 5)])
        arcs.append(pts)

    def ring(refs):
        out = []
        for r in refs:
            pts = arcs[r] if r >= 0 else arcs[~r][::-1]
            out.extend(pts if not out else pts[1:])
        return out

    result = []
    for g in next(iter(topo["objects"].values()))["geometries"]:
        polys = g["arcs"] if g["type"] == "MultiPolygon" else [g["arcs"]]
        props = g["properties"]
        # outer rings only
        result.append({"label": label(props["code"], props["name"]), "rings": [ring(p[0]) for p in polys]})
    out = Path(__file__).resolve().parent.parent / "data" / "geo" / "kr_districts.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(result)} districts, {out.stat().st_size // 1024} KB -> {out}")


if __name__ == "__main__":
    main()
