"""把 world-atlas 的 TopoJSON 解成"地球组件"用的紧凑 GeoJSON。

为什么单独预处理
----------------
在线仪表板与离线报告都要内联一份世界轮廓：运行时不能联网，也不该依赖
geopandas / topojson 这类重库。所以这里一次性把 110m 的国界解成
`[[lon,lat], ...]` 的紧凑点串，四舍五入到 2 位小数，只留画图要用的
名称、质心与轮廓。

输出：data/world_countries.json
    [{"name": "United Kingdom", "c": [lon, lat], "p": [[[lon,lat],...], ...]}, ...]

用法：python scripts/build_world_geo.py
（`data/raw/countries-110m.json` 不在时会自动下载一次，之后完全离线）
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "raw" / "countries-110m.json"
OUT = ROOT / "data" / "world_countries.json"
SRC_URL = "https://cdn.jsdelivr.net/npm/world-atlas@2/countries-110m.json"

# 太小的岛（点数 < 4 或跨度 < 0.6°）不画：110m 数据里它们只有 3~4 个点，画出来是噪点
MIN_POINTS = 4
MIN_SPAN = 0.6


def decode_arcs(topo: dict) -> list[list[tuple[float, float]]]:
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx
            y += dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)
    return arcs


def ring_from_arcs(arc_ids: list[int], arcs: list[list[tuple[float, float]]]) -> list[tuple[float, float]]:
    ring: list[tuple[float, float]] = []
    for aid in arc_ids:
        idx = aid if aid >= 0 else ~aid
        pts = arcs[idx] if aid >= 0 else list(reversed(arcs[idx]))
        if ring and pts:
            pts = pts[1:]          # 相邻 arc 共享端点，去掉重复
        ring.extend(pts)
    return ring


def span(ring: list[tuple[float, float]]) -> float:
    lons = [p[0] for p in ring]
    lats = [p[1] for p in ring]
    return max(max(lons) - min(lons), max(lats) - min(lats))


def round_ring(ring: list[tuple[float, float]]) -> list[list[float]]:
    out = [[round(x, 2), round(y, 2)] for x, y in ring]
    if out and out[0] != out[-1]:
        out.append(out[0])
    return out


def ensure_source() -> None:
    """源 TopoJSON 不在时下载一次（只在首次或删掉 data/raw 后发生）。"""
    if SRC.exists():
        return
    SRC.parent.mkdir(parents=True, exist_ok=True)
    print(f"下载 {SRC_URL} ...")
    urllib.request.urlretrieve(SRC_URL, SRC)
    print(f"完成：{SRC.stat().st_size:,} 字节")


def main() -> None:
    ensure_source()
    topo = json.loads(SRC.read_text(encoding="utf-8"))
    arcs = decode_arcs(topo)
    geoms = topo["objects"]["countries"]["geometries"]

    out = []
    dropped = 0
    for g in geoms:
        name = (g.get("properties") or {}).get("name") or ""
        if not name:
            continue
        gtype = g["type"]
        if gtype == "Polygon":
            rings = [ring_from_arcs(r, arcs) for r in g["arcs"]]
        elif gtype == "MultiPolygon":
            rings = [ring_from_arcs(r, arcs) for poly in g["arcs"] for r in poly]
        else:
            continue

        keep = []
        for r in rings:
            if len(r) >= MIN_POINTS and span(r) >= MIN_SPAN:
                keep.append(round_ring(r))
            else:
                dropped += 1
        if not keep:
            continue

        # 质心用最大环的平均点（够用：只用来放"数据柱"和文字）
        biggest = max(keep, key=len)
        cx = sum(p[0] for p in biggest) / len(biggest)
        cy = sum(p[1] for p in biggest) / len(biggest)
        out.append({"name": name, "c": [round(cx, 2), round(cy, 2)], "p": keep})

    out.sort(key=lambda d: d["name"])
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    pts = sum(len(r) for d in out for r in d["p"])
    print(f"国家/地区 {len(out)} 个，轮廓点 {pts:,}，丢弃小岛 {dropped} 个")
    print(f"写出 {OUT} （{OUT.stat().st_size / 1024:.0f} KB）")


if __name__ == "__main__":
    main()
