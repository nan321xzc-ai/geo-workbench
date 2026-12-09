"""纯手绘 SVG / HTML 图表，不依赖任何前端库，离线可用。

颜色一律写成 style="fill:var(--x)"：跟着深色 / 浅色主题走（SVG 属性里写 var() 有的浏览器不认）。

动效全部用 CSS 完成（见 ui_assets.CSS 里的 .draw / .pop / .grow），
没有 JS 也能正常显示最终状态；系统开启「减少动画」时直接显示终态。
"""

from __future__ import annotations

import html


def _esc(s) -> str:
    return html.escape(str(s), quote=True)


def _fmt(v, fmt) -> str:
    if fmt is None:
        return str(v)
    if callable(fmt):
        return fmt(v)
    try:
        return str(fmt).format(v)
    except Exception:
        return str(v)


def _path(pts) -> str:
    return "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts)


def line_chart(points, width=620, height=250, color="var(--accent)",
               fmt=None, ylabel_fmt=None, ids=None) -> str:
    """points: [(label, 0..1)]；最后一个点高亮并标数值。"""
    fmt = fmt or (lambda v: f"{v:.0%}")
    ylabel_fmt = ylabel_fmt or fmt
    if not points:
        return '<div class="empty">暂无趋势数据，先跑一轮采集</div>'

    pl, pr, pt, pb = 46, 20, 18, 32
    iw, ih = width - pl - pr, height - pt - pb
    n = len(points)
    top = max(float(v) for _, v in points)
    ymax = min(1.0, max(0.2, round(top * 1.3 + 0.049, 1)))

    def x_of(i):
        return pl + (iw * i / (n - 1) if n > 1 else iw / 2)

    def y_of(v):
        v = max(0.0, min(ymax, float(v)))
        return pt + ih * (1 - v / ymax)

    parts = [f'<svg viewBox="0 0 {width} {height}" class="chart" role="img" aria-label="趋势">']
    for k in range(4):
        v = ymax * k / 3
        y = y_of(v)
        parts.append(f'<line x1="{pl}" y1="{y:.1f}" x2="{width - pr}" y2="{y:.1f}" style="stroke:var(--grid)"/>')
        parts.append(f'<text x="{pl - 10}" y="{y + 4:.1f}" text-anchor="end" class="ax">{_esc(ylabel_fmt(v))}</text>')

    pts = [(x_of(i), y_of(v)) for i, (_, v) in enumerate(points)]
    line = _path(pts)
    if n > 1:
        area = line + f" L{pts[-1][0]:.1f} {pt + ih} L{pts[0][0]:.1f} {pt + ih} Z"
        parts.append(f'<path class="fade" d="{area}" style="fill:{color}"/>')
        parts.append(f'<path class="draw" pathLength="1" d="{line}" fill="none" style="stroke:{color}" '
                     f'stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>')

    step = max(1, n // 7)
    for i, ((label, v), (cx, cy)) in enumerate(zip(points, pts)):
        last = i == n - 1
        tip = f"{label}：{fmt(v)}" + (f" · 批次 #{ids[i]}" if ids and i < len(ids) and ids[i] else "")
        parts.append(
            f'<circle class="pop" style="--d:{0.45 + i * 0.06:.2f}s" cx="{cx:.1f}" cy="{cy:.1f}" '
            f'r="{5 if last else 3.5}" style="fill:{color if last else "var(--panel)"};'
            f'stroke:{color if last else "var(--dot-stroke)"}" stroke-width="1.8"><title>{_esc(tip)}</title></circle>')
        if i % step == 0 or last:
            parts.append(f'<text x="{cx:.1f}" y="{height - 8}" text-anchor="middle" class="ax">{_esc(label)}</text>')
    lx, ly = pts[-1]
    parts.append(f'<text x="{lx - 10:.1f}" y="{ly - 14:.1f}" text-anchor="end" class="lbl-pt">'
                 f'{_esc(fmt(points[-1][1]))}</text>')
    parts.append("</svg>")
    return "".join(parts)


def spark(values, width=360, height=64) -> str:
    """首页大数字下面的小走势线：灰线 + 最后一个点高亮。"""
    if len(values) < 2:
        return ""
    p = 6
    top = max(values) * 1.2 or 1
    n = len(values)
    pts = [(p + (width - 2 * p) * i / (n - 1), height - p - (height - 2 * p) * v / top)
           for i, v in enumerate(values)]
    lx, ly = pts[-1]
    return (f'<svg class="chart spark" viewBox="0 0 {width} {height}" role="img" '
            f'aria-label="最近 {n} 次提及率走势">'
            f'<path class="draw" pathLength="1" d="{_path(pts)}" fill="none" style="stroke:var(--spark)" '
            f'stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
            f'<circle class="pop" style="--d:.85s;fill:var(--accent)" cx="{lx:.1f}" cy="{ly:.1f}" r="5"/></svg>')


def hbars(items, unit="", max_value=None, fmt=None) -> str:
    """横向条形。items: [(label, value)] 或 [(label, value, is_self, is_low)]。"""
    if not items:
        return '<div class="empty">暂无数据</div>'
    top = max_value or max(float(it[1]) for it in items) or 1
    rows = []
    for it in items:
        label, value = it[0], it[1]
        self_ = len(it) > 2 and it[2]
        low = len(it) > 3 and it[3]
        w = max(1.5, min(100.0, float(value) / top * 100))
        shown = _fmt(value, fmt) if fmt else f"{value}{unit}"
        rows.append(
            f'<div class="br{" self" if self_ else ""}{" low" if low else ""}">'
            f'<span class="bn" title="{_esc(label)}">{_esc(label)}</span>'
            f'<span class="bt"><i style="width:{w:.1f}%"></i></span>'
            f'<span class="bv num">{_esc(shown)}</span></div>')
    return '<div class="bars">' + "".join(rows) + "</div>"


def bar_chart(items, width=580, row_h=34, color=None, fmt=None, label_w=104,
              max_value=None) -> str:
    """兼容旧接口：items: [(label, number)]。"""
    return hbars(items, max_value=max_value, fmt=fmt)


def quadrant(x: float, y: float, width=520, height=420,
             x_label="站内 AI 抓取就绪度", y_label="外部提及率",
             corners=None, tx: float = 0.5, ty: float = 0.5) -> str:
    """二维象限图：x = 能不能被吃到，y = 有没有被推荐。tx / ty 是及格线。"""
    corners = corners or {"tl": "曝光靠外部", "tr": "双高 · 份额战",
                          "bl": "双低 · 冷启动", "br": "能抓到 · 没被推荐"}
    pl, pr, pt, pb = 56, 20, 20, 50
    iw, ih = width - pl - pr, height - pt - pb
    cx, cy = pl + iw * tx, pt + ih * (1 - ty)
    x = max(0.0, min(1.0, x or 0))
    y = max(0.0, min(1.0, y or 0))
    px, py = pl + iw * x, pt + ih * (1 - y)
    here = ("t" if y >= ty else "b") + ("r" if x >= tx else "l")

    blocks = [
        ("tl", pl, pt, cx - pl, cy - pt, pl + 14, pt + 24, "start"),
        ("tr", cx, pt, pl + iw - cx, cy - pt, pl + iw - 14, pt + 24, "end"),
        ("bl", pl, cy, cx - pl, pt + ih - cy, pl + 14, pt + ih - 14, "start"),
        ("br", cx, cy, pl + iw - cx, pt + ih - cy, pl + iw - 14, pt + ih - 14, "end"),
    ]
    s = [f'<svg viewBox="0 0 {width} {height}" class="chart" role="img" aria-label="诊断象限">']
    for key, bx, by, bw, bh, lx, ly, anchor in blocks:
        on = key == here
        s.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{max(0, bw):.1f}" height="{max(0, bh):.1f}" '
                 f'style="fill:{"var(--q-on)" if on else "var(--q-bg)"}"/>')
        s.append(f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" '
                 f'style="font:13px var(--sans);fill:{"var(--accent-ink)" if on else "var(--faint)"}">'
                 f'{_esc(corners[key])}</text>')
    s.append(f'<line x1="{cx:.1f}" y1="{pt}" x2="{cx:.1f}" y2="{pt + ih}" style="stroke:var(--q-line)" stroke-dasharray="4 4"/>')
    s.append(f'<line x1="{pl}" y1="{cy:.1f}" x2="{pl + iw}" y2="{cy:.1f}" style="stroke:var(--q-line)" stroke-dasharray="4 4"/>')
    s.append(f'<text x="{pl + iw / 2:.1f}" y="{height - 12}" text-anchor="middle" '
             f'style="font:13px var(--sans);fill:var(--muted)">{_esc(x_label)} →</text>')
    s.append(f'<text x="16" y="{pt + ih / 2:.1f}" text-anchor="middle" transform="rotate(-90 16 {pt + ih / 2:.1f})" '
             f'style="font:13px var(--sans);fill:var(--muted)">{_esc(y_label)} →</text>')
    s.append(f'<text x="{pl}" y="{pt + ih + 18}" class="ax">0</text>'
             f'<text x="{pl + iw}" y="{pt + ih + 18}" text-anchor="end" class="ax">100</text>'
             f'<text x="{pl - 8}" y="{pt + 12}" text-anchor="end" class="ax">100%</text>'
             f'<text x="{pl - 8}" y="{pt + ih}" text-anchor="end" class="ax">0%</text>')
    # 点从中心飞到实际位置
    dx, dy = pl + iw / 2 - px, pt + ih / 2 - py
    label_x = px + 14 if px < pl + iw - 90 else px - 14
    anchor = "start" if px < pl + iw - 90 else "end"
    s.append(f'<g class="qpt" style="--dx:{dx:.1f}px;--dy:{dy:.1f}px">'
             f'<circle class="halo" cx="{px:.1f}" cy="{py:.1f}" r="9" style="fill:var(--accent)"/>'
             f'<circle cx="{px:.1f}" cy="{py:.1f}" r="7" style="fill:var(--accent);stroke:var(--panel)" stroke-width="2"/>'
             f'<text x="{label_x:.1f}" y="{py + 5:.1f}" text-anchor="{anchor}" '
             f'style="font:600 13px var(--mono);fill:var(--ink)">{int(round(x * 100))} / {int(round(y * 100))}%</text></g>')
    s.append("</svg>")
    return "".join(s)


def meter(rate: float, color="var(--accent)") -> str:
    """细进度条。"""
    pct = max(0.0, min(1.0, float(rate or 0))) * 100
    return (f'<div class="meter"><div class="meter-fill" style="width:{pct:.1f}%;'
            f'background:{color}"></div></div>')
