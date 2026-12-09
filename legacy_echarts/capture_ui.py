"""用 Playwright 打开本地驾驶舱并分段截图，顺带收集前端报错。

运行前先启动服务：python app.py
"""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "outputs" / "figures"
OUT.mkdir(parents=True, exist_ok=True)
URL = "http://127.0.0.1:8766/"


def main() -> int:
    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1600, "height": 1000}, device_scale_factor=1)
        page.on("console", lambda message: errors.append(f"[console:{message.type}] {message.text}") if message.type == "error" else None)
        page.on("pageerror", lambda error: errors.append(f"[pageerror] {error}"))

        page.goto(URL, wait_until="networkidle")
        page.wait_for_selector(".hero")
        page.wait_for_timeout(2600)
        page.screenshot(path=str(OUT / "ui_top.png"))

        for selector, name in [
            ("#card-calendar", "ui_section_calendar"),
            ("#card-country", "ui_section_country"),
            ("#card-risk", "ui_section_risk"),
            (".signal-panel", "ui_section_signal"),
            (".page-foot", "ui_section_footer"),
        ]:
            page.evaluate("(sel) => document.querySelector(sel).scrollIntoView({block: 'start'})", selector)
            page.wait_for_timeout(700)
            page.screenshot(path=str(OUT / f"{name}.png"))

        # 切换市场，验证联动请求与 KPI 刷新
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(400)
        page.select_option("#country-select", "Spain")
        page.wait_for_timeout(1800)
        page.screenshot(path=str(OUT / "ui_spain.png"))
        page.select_option("#country-select", "ALL")
        page.wait_for_timeout(1200)

        # 打开口径弹窗
        page.click("#method-btn")
        page.wait_for_timeout(900)
        page.screenshot(path=str(OUT / "ui_modal.png"))
        page.evaluate("document.querySelector('#modal-close').click()")
        page.wait_for_timeout(400)

        # 打开商品下钻：用 ECharts 坐标换算点击商品榜最上面一根条
        page.evaluate("document.querySelector('#card-product').scrollIntoView({block: 'center'})")
        page.wait_for_timeout(600)
        pixel = page.evaluate(
            """() => {
                const dom = document.getElementById('chart-product');
                const chart = echarts.getInstanceByDom(dom);
                const option = chart.getOption();
                const index = option.series[0].data.length - 1;
                const value = option.series[0].data[index].value;
                const point = chart.convertToPixel({seriesIndex: 0}, [value * 0.4, index]);
                const rect = dom.getBoundingClientRect();
                return {x: rect.left + point[0], y: rect.top + point[1]};
            }"""
        )
        page.mouse.click(pixel["x"], pixel["y"])
        page.wait_for_timeout(1800)
        page.screenshot(path=str(OUT / "ui_drawer.png"))
        page.evaluate("document.querySelector('#drawer-close').click()")

        browser.close()

    if errors:
        print("前端报错：")
        for error in errors:
            print("  " + error)
    else:
        print("前端无控制台错误。")
    print(f"截图输出：{OUT}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
