"""把工程按“干净的文件树”推到 GitHub 仓库（用 Git Data API，一次一个提交）。

为什么不直接用 git
------------------
这台机器没装 git，也没有配凭据。GitHub 的 Git Data API 可以在纯 HTTP 下完成同样的事：
建 blob → 建 tree → 建 commit → 更新分支，而且不会把 token 写进 `.git/config`。

用法
----
1. 去 GitHub 生成一个 **classic token**（Settings → Developer settings → Personal access
   tokens → Tokens (classic)），勾选 `repo` 权限即可；用完可以立刻删掉。
2. 运行：

       python scripts\\upload_github.py --repo Octy-10/retail-insight --token ghp_xxx
       python scripts\\upload_github.py --repo Octy-10/retail-insight --token ghp_xxx --create --private

   `--create` 表示仓库不存在就先建；`--dry-run` 只列出会上传哪些文件。

上传范围与 `dist/` 里的压缩包一致：代码、文档、离线报告、`data/processed` 与地图数据；
不含 `data/raw`（原始 xlsx/zip）、`data/cache`、`snapshots/`、临时调试脚本。
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.github.com"

# 明确要带的顶层条目
INCLUDE = [
    "app.py", "requirements.txt", "start.bat", "README.md", "CHANGELOG.md",
    "LICENSE", "GITEE.md", ".gitignore", ".gitattributes",
    "src", "tests", "scripts", "说明", "design", "legacy_echarts", "reports",
    ".streamlit",
]
# 大小与二进制限制：单个文件 95 MB（GitHub 硬上限 100 MB）
MAX_BYTES = 95 * 1024 * 1024


def skip(path: Path) -> bool:
    parts = set(path.parts)
    if "__pycache__" in parts or ".git" in parts:
        return True
    if path.suffix in {".pyc", ".log"}:
        return True
    name = path.name
    if name.startswith("_") and name.endswith(".txt"):
        return True
    return False


def collect() -> list[tuple[str, Path]]:
    """返回 [(仓库内相对路径, 本地绝对路径)]，按路径排序。"""
    items: list[tuple[str, Path]] = []
    for name in INCLUDE:
        p = ROOT / name
        if not p.exists():
            continue
        if p.is_file():
            items.append((name, p))
            continue
        for f in p.rglob("*"):
            if f.is_file() and not skip(f):
                items.append((f.relative_to(ROOT).as_posix(), f))
    # data/processed 与两份地图数据
    for name in ["data/processed", "data/world_countries.json",
                 "data/category_map.csv", "data/raw/sha256.txt"]:
        p = ROOT / name
        if p.is_file():
            items.append((name, p))
        elif p.is_dir():
            for f in p.rglob("*"):
                if f.is_file() and not skip(f):
                    items.append((f.relative_to(ROOT).as_posix(), f))
    return sorted(set(items))


def api(path: str, token: str, method: str = "GET", payload: dict | None = None):
    url = path if path.startswith("http") else API + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "retail-insight-uploader")
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            body = r.read().decode()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:400]
        raise SystemExit(f"[失败] {method} {path} → {e.code}\n{detail}") from None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="owner/name")
    ap.add_argument("--token", default=os.environ.get("GITHUB_TOKEN", ""))
    ap.add_argument("--branch", default="main")
    ap.add_argument("--message", default="")
    ap.add_argument("--create", action="store_true", help="仓库不存在时新建")
    ap.add_argument("--private", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    files = collect()
    total = sum(p.stat().st_size for _, p in files)
    too_big = [(k, p.stat().st_size) for k, p in files if p.stat().st_size > MAX_BYTES]
    print(f"[计划] {len(files)} 个文件，共 {total / 1024 / 1024:.1f} MB")
    if too_big:
        for k, n in too_big:
            print(f"  [过大] {k} {n / 1024 / 1024:.1f} MB")
        return 1
    if args.dry_run:
        for k, p in files:
            print(f"  {p.stat().st_size:>9,}  {k}")
        return 0

    if not args.token:
        print("[失败] 需要 --token 或环境变量 GITHUB_TOKEN")
        return 1

    owner, name = args.repo.split("/", 1)
    message = args.message or "feat: 更新到 v1.11.0（下线英文版、削减图表下发量）"

    # 1. 仓库存在性
    try:
        repo = api(f"/repos/{owner}/{name}", args.token)
        print(f"[仓库] 已存在：{repo['html_url']}（{repo['default_branch']}）")
        branch = repo.get("default_branch") or args.branch
        empty = False
    except SystemExit:
        if not args.create:
            print(f"[失败] 仓库 {args.repo} 不存在；加 --create 可新建")
            return 1
        repo = api("/user/repos", args.token, "POST", {
            "name": name, "private": bool(args.private), "auto_init": False,
            "description": "电商销售与用户行为洞察 · UCI Online Retail II · Streamlit 仪表盘",
        })
        print(f"[仓库] 已新建：{repo['html_url']}")
        branch, empty = args.branch, True

    # 2. 空仓库时先建一次提交，避免 ref 不存在
    ref = None
    if not empty:
        try:
            ref = api(f"/repos/{owner}/{name}/git/ref/heads/{branch}", args.token)
        except SystemExit:
            ref = None
    if ref is None:
        empty = True

    # 3. 逐个文件建 blob
    entries = []
    for i, (rel, path) in enumerate(files, 1):
        blob = api(f"/repos/{owner}/{name}/git/blobs", args.token, "POST", {
            "content": base64.b64encode(path.read_bytes()).decode(),
            "encoding": "base64",
        })
        mode = "100755" if rel.endswith((".bat", ".sh")) else "100644"
        entries.append({"path": rel, "mode": mode, "type": "blob", "sha": blob["sha"]})
        if i % 20 == 0 or i == len(files):
            print(f"  已上传 blob {i}/{len(files)}")

    # 4. tree → commit → 更新分支
    tree = api(f"/repos/{owner}/{name}/git/trees", args.token, "POST", {"tree": entries})
    parents = [ref["object"]["sha"]] if ref else []
    commit = api(f"/repos/{owner}/{name}/git/commits", args.token, "POST", {
        "message": message, "tree": tree["sha"], "parents": parents,
    })
    if ref:
        api(f"/repos/{owner}/{name}/git/refs/heads/{branch}", args.token, "PATCH", {
            "sha": commit["sha"], "force": False,
        })
    else:
        api(f"/repos/{owner}/{name}/git/refs", args.token, "POST", {
            "ref": f"refs/heads/{branch}", "sha": commit["sha"],
        })

    print(f"[完成] {repo['html_url']}/tree/{branch}")
    print(f"[提交] {commit['sha'][:8]}  {message}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
