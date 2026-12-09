"""把 Streamlit 自带 index.html 的 `<html lang="en">` 改成中文，并关掉浏览器自动翻译。

为什么需要这一步
----------------
Streamlit 的前端入口 `streamlit/static/index.html` 里写死了 `<html lang="en">`。
中文页面配上这个语言声明，Edge / Chrome 会判定"这是一张英文页面"，然后**自动翻译成中文**：
文字没变，但翻译器把每个文本节点换成了带 `<font>` 的包装节点。React 下一次重跑要替换
这些节点时找不到原来的子节点，直接抛

    NotFoundError: 在"节点"上执行"removeChild"失败：要移除的节点不是该节点的子节点

表现就是整块区域变成一屏红色报错（本项目出现在「05 结论与口径」）。

脚本做的事（幂等，可重复运行）
------------------------------
1. 备份为 `index.html.orig`（只备份一次）；
2. `<html lang="en">` → `<html lang="zh-CN" translate="no" class="notranslate">`；
3. `<head>` 里补一条 `<meta name="google" content="notranslate">`。

重装 / 升级 Streamlit 会把文件还原，所以 `start.bat` 每次启动都会跑一遍本脚本。
离线报告（reports/*.html）自带正确语言声明，不受影响。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

WANT_TAG = '<html lang="zh-CN" translate="no" class="notranslate">'
META = '<meta name="google" content="notranslate">'


def streamlit_index() -> Path | None:
    """定位 Streamlit 安装目录里的静态入口文件。"""
    try:
        import streamlit  # noqa: PLC0415 —— 只在真正运行时才需要
    except ImportError:
        return None
    p = Path(streamlit.__file__).resolve().parent / "static" / "index.html"
    return p if p.exists() else None


def patch(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if 'lang="zh-CN"' in text and META in text:
        return "已经改过，跳过"

    backup = path.with_suffix(".html.orig")
    if not backup.exists():
        backup.write_text(text, encoding="utf-8")

    new, n = re.subn(r"<html[^>]*>", WANT_TAG, text, count=1)
    if n == 0:
        return "找不到 <html> 标签，未修改"
    if META not in new:
        new = new.replace("<head>", "<head>\n    " + META, 1)
    path.write_text(new, encoding="utf-8")
    return "已改：html lang=zh-CN + translate=no + notranslate meta"


def main() -> int:
    path = streamlit_index()
    if path is None:
        print("[跳过] 没找到 Streamlit 的 index.html（不影响页面功能）")
        return 0
    print(f"[浏览器语言] {path}")
    print("[浏览器语言] " + patch(path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
