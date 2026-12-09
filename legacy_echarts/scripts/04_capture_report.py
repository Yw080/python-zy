"""给静态报告截图，用于提交材料与自检。

运行前先执行 python scripts/02_build_report.py。
"""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports" / "return_risk_report.html"
OUT = ROOT / "outputs" / "figures"


def main() -> int:
    if not REPORT.exists():
        print("报告不存在，请先运行 python scripts/02_build_report.py")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(REPORT.as_uri(), wait_until="load")
        page.wait_for_timeout(1800)
        page.screenshot(path=str(OUT / "report_top.png"))
        page.evaluate("window.scrollTo(0, document.body.scrollHeight * 0.42)")
        page.wait_for_timeout(700)
        page.screenshot(path=str(OUT / "report_mid.png"))
        page.evaluate("window.scrollTo(0, document.body.scrollHeight * 0.78)")
        page.wait_for_timeout(700)
        page.screenshot(path=str(OUT / "report_tail.png"))
        browser.close()
    print("报告截图输出：", OUT)
    if errors:
        print("页面报错：", errors)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
