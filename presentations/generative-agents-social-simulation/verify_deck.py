"""演示页验收脚本：逐页渲染 + 版面溢出检查 + 小窗口鼠标连续翻页与徽标遮挡检查。"""
import json
import pathlib
import sys

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
URL = (HERE / "index.html").as_uri()
SHOTS = HERE / "verify_shots"
SHOTS.mkdir(exist_ok=True)

STAGE_W, STAGE_H = 960, 540
CONTENT_BOTTOM = 474          # 正文不得越过（下方留给页码与翻页条）
BADGE_ZONES = {               # 模拟平台徽标可能出现的四个角（宽 x 高）
    "bottom-right": (132, 34),
    "bottom-left": (132, 34),
    "top-right": (132, 34),
    "top-left": (132, 34),
}

MEASURE_JS = """
() => {
  const slide = document.querySelector('.slide.on');
  const out = [];
  const walk = (el) => {
    for (const c of el.children) {
      const r = c.getBoundingClientRect();
      const cls = c.className && c.className.baseVal !== undefined ? c.className.baseVal : (c.className || '');
      const safe = !!c.closest('.badge, .src, .credit');
      out.push({tag: c.tagName.toLowerCase(), cls: String(cls), safe: safe, x: r.x, y: r.y, w: r.width, h: r.height, bottom: r.bottom, right: r.right});
      walk(c);
    }
  };
  walk(slide);
  return out;
}
"""


def overflow_report(page):
    boxes = page.evaluate(MEASURE_JS)
    problems = []
    for b in boxes:
        if b["w"] <= 0 or b["h"] <= 0:
            continue
        cls = b["cls"]
        if b["x"] < -0.5 or b["right"] > STAGE_W + 0.5 or b["y"] < -0.5 or b["bottom"] > STAGE_H + 0.5:
            problems.append(f"越出舞台: <{b['tag']} class={cls}> rect=({b['x']:.0f},{b['y']:.0f},{b['w']:.0f}x{b['h']:.0f})")
        elif (not b["safe"] and "bg" not in cls and "veil" not in cls and "box" not in cls
              and b["bottom"] > CONTENT_BOTTOM):
            problems.append(f"压到下方安全区: <{b['tag']} class={cls}> bottom={b['bottom']:.0f}")
    return problems


def hit_test(page):
    """下一页按钮中心点是否真的能点到按钮本身，以及按钮是否完整落在视口内。"""
    return page.evaluate("""
    () => {
      const btn = document.getElementById('next');
      const r = btn.getBoundingClientRect();
      const cx = r.x + r.width / 2, cy = r.y + r.height / 2;
      const top = document.elementFromPoint(cx, cy);
      return {
        rect: {x: r.x, y: r.y, w: r.width, h: r.height},
        vw: window.innerWidth, vh: window.innerHeight,
        hit: top === btn || btn.contains(top),
        hitTag: top ? top.tagName + '#' + (top.id || '') : null,
        ind: document.getElementById('ind').textContent,
        disabled: btn.disabled
      };
    }
    """)


def badge_overlap(rect, vw, vh):
    """下一页按钮与四个角上的模拟平台徽标是否相交。"""
    hits = []
    for name, (bw, bh) in BADGE_ZONES.items():
        if name == "bottom-right":
            bx, by = vw - bw - 12, vh - bh - 12
        elif name == "bottom-left":
            bx, by = 12, vh - bh - 12
        elif name == "top-right":
            bx, by = vw - bw - 12, 12
        else:
            bx, by = 12, 12
        ix = max(0, min(rect["x"] + rect["w"], bx + bw) - max(rect["x"], bx))
        iy = max(0, min(rect["y"] + rect["h"], by + bh) - max(rect["y"], by))
        if ix * iy > 0:
            hits.append(f"{name}({ix:.0f}x{iy:.0f})")
    return hits


def main():
    report = {"overflow": {}, "small_window": {}, "keyboard": {}}
    with sync_playwright() as p:
        browser = p.chromium.launch()

        # ── A. 960x540 逐页版面检查（缩放 1:1） ───────────────
        page = browser.new_page(viewport={"width": STAGE_W, "height": STAGE_H}, device_scale_factor=2)
        page.goto(URL)
        page.wait_for_timeout(400)
        for n in range(1, 11):
            if n > 1:
                page.keyboard.press("ArrowRight")
                page.wait_for_timeout(120)
            problems = overflow_report(page)
            report["overflow"][f"p{n}"] = problems
            page.screenshot(path=str(SHOTS / f"slide-{n:02d}.png"))
        page.close()

        # ── B. 小窗口：鼠标连续点「下一页」 ───────────────────
        for vw, vh in [(640, 400), (560, 360), (480, 300), (400, 300), (1280, 720)]:
            page = browser.new_page(viewport={"width": vw, "height": vh}, device_scale_factor=2)
            page.goto(URL)
            page.wait_for_timeout(300)
            steps, overlaps, misses = [], [], []
            for n in range(1, 10):
                info = hit_test(page)
                ov = badge_overlap(info["rect"], info["vw"], info["vh"])
                if ov:
                    overlaps.append(f"p{n}: {','.join(ov)}")
                if not info["hit"]:
                    misses.append(f"p{n}: 命中 {info['hitTag']}")
                page.mouse.click(info["rect"]["x"] + info["rect"]["w"] / 2,
                                 info["rect"]["y"] + info["rect"]["h"] / 2)
                page.wait_for_timeout(90)
                after = page.evaluate("() => document.getElementById('ind').textContent")
                steps.append(f"{n}->{after}")
            end = hit_test(page)
            report["small_window"][f"{vw}x{vh}"] = {
                "steps": steps,
                "next_rect": {k: round(v, 1) for k, v in end["rect"].items()},
                "badge_overlaps": overlaps,
                "click_misses": misses,
                "last_page_button_disabled": end["disabled"],
            }
            if vw == 640:
                page.screenshot(path=str(SHOTS / "small-640x400-p10.png"))
                page.keyboard.press("Home")
                page.wait_for_timeout(120)
                page.screenshot(path=str(SHOTS / "small-640x400-p01.png"))
            page.close()

        # ── C. 键盘翻页 ──────────────────────────────────────
        page = browser.new_page(viewport={"width": 960, "height": 540})
        page.goto(URL)
        page.wait_for_timeout(250)
        seq = []
        for key in ["ArrowRight", "ArrowRight", " ", "PageDown", "ArrowLeft", "PageUp", "End", "Home"]:
            page.keyboard.press(key)
            page.wait_for_timeout(70)
            seq.append(f"{key}->{page.evaluate('() => document.getElementById(\'ind\').textContent')}")
        report["keyboard"]["sequence"] = seq
        page.close()
        browser.close()

    print(json.dumps(report, ensure_ascii=False, indent=2))
    bad = {k: v for k, v in report["overflow"].items() if v}
    any_overlap = any(v["badge_overlaps"] or v["click_misses"] for v in report["small_window"].values())
    print("\n=== 汇总 ===")
    print("版面问题页:", bad if bad else "无")
    print("小窗口遮挡/点不中:", "有" if any_overlap else "无")
    return 1 if (bad or any_overlap) else 0


if __name__ == "__main__":
    sys.exit(main())
