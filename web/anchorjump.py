"""锚点跳转与固定头部遮挡 —— 核心模块。

围绕六类线上问题给出纯 Python 的可测试实现：

1. 滚动按工具栏偏移 —— :func:`anc_toolbar_offset`
2. 位置按内容重算   —— :func:`anc_recalc_after_load`
3. 回退按恢复优先   —— :func:`anc_back_restore`
4. 链接按规范编码   —— :func:`anc_link_encode`
5. 标识按唯一生成   —— :func:`anc_id_unique`
6. 跳转按元素可见   —— :func:`anc_element_visible`

其余 9 个 ``*_anchorjump`` 函数是这些原语在加载、构建、渲染、校验、
度量、审计、兜底、确定性、重放整条生命周期上的组装。

所有对外函数都带默认参数，因此 ``fn(1)`` 这种契约调用也能正常工作：
非字典入参会被归一化成空上下文。
"""

from __future__ import annotations

import re
from urllib.parse import quote, unquote

__all__ = [
    # 六个修复原语
    "anc_toolbar_offset",
    "anc_recalc_after_load",
    "anc_link_encode",
    "anc_id_unique",
    "anc_element_visible",
    "anc_back_restore",
    # 生命周期
    "load_anchorjump",
    "build_anchorjump",
    "render_anchorjump",
    "validate_anchorjump",
    "metrics_anchorjump",
    "audit_anchorjump",
    "fallback_anchorjump",
    "determinism_anchorjump",
    "replay_anchorjump",
    # 辅助函数（供组合与测试复用）
    "slugify",
    "encode_fragment",
    "decode_fragment",
    "scroll_target",
    "unique_id",
    "is_visible",
]


# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------

def _as_ctx(ctx):
    """把任意入参归一化成上下文字典；``None``/非映射值视为空上下文。"""
    if isinstance(ctx, dict):
        return dict(ctx)
    return {}


_SLUG_STRIP_RE = re.compile(r"[^\w一-鿿]+", re.UNICODE)
_SLUG_DASH_RE = re.compile(r"-+")


def slugify(text):
    """把标题转成锚点标识：小写、空格/标点转 ``-``、中文保留。

    例：``"第 1 章 入门！"`` -> ``"第-1-章-入门"``。
    """
    if text is None:
        return ""
    s = str(text).strip().lower()
    s = _SLUG_STRIP_RE.sub("-", s)
    s = _SLUG_DASH_RE.sub("-", s).strip("-_")
    return s


def encode_fragment(anchor):
    """按规范对片段做百分号编码（RFC 3986 片段字符集）。

    保留不编码：字母数字以及 ``-_.~!$&'()*+,;=:@/?``。
    空格编码为 ``%20``（而不是 ``+``，``+`` 在 hash 里不会被解码成空格），
    中文按 UTF-8 字节编码。已编码的输入先解码再统一编码，避免双重编码。
    """
    if anchor is None:
        return ""
    return quote(unquote(str(anchor)), safe="!$&'()*+,;=:@/?-._~")


def decode_fragment(fragment):
    """解码哈希片段，兼容 ``%20`` 与历史遗留的 ``+`` 形式。"""
    if fragment is None:
        return ""
    return unquote(str(fragment)).replace("+", " ")


def _strip_hash(href):
    """取 ``href`` 中 ``#`` 之后的原始片段（可能仍是百分号编码形态）。"""
    if href is None:
        return ""
    s = str(href)
    i = s.find("#")
    return s[i + 1:] if i >= 0 else s


def is_visible(el):
    """元素可见性判定。

    显式 ``visible=False``、``display='none'``、``visibility='hidden'``
    或零宽/零高均视为不可见；缺省视为可见。
    """
    if not isinstance(el, dict):
        return False
    if el.get("visible") is False:
        return False
    if el.get("display") == "none":
        return False
    if el.get("visibility") == "hidden":
        return False
    if el.get("width", 1) == 0 or el.get("height", 1) == 0:
        return False
    return True


def scroll_target(element_top, toolbar_height, gap=0):
    """计算滚动目标位置：元素顶边减去工具栏高度再留间距，不允许为负。"""
    return max(0, int(element_top) - int(toolbar_height) - int(gap))


def unique_id(base, existing):
    """在已占用标识集合中为 ``base`` 找一个唯一标识，冲突时追加 ``-2/-3…``。

    空基名回退到 ``section``。返回值不会出现在 ``existing`` 中。
    """
    base = slugify(base) or "section"
    candidate = base
    n = 2
    while candidate in existing:
        candidate = f"{base}-{n}"
        n += 1
    return candidate


# ---------------------------------------------------------------------------
# 1. 滚动按工具栏偏移
# ---------------------------------------------------------------------------

def anc_toolbar_offset(ctx=None):
    """计算锚点滚动位置，固定工具栏高度参与偏移。

    上下文字段：
      - ``element_top``: 目标元素距文档顶部的位置（默认 0）
      - ``toolbar_height``: 固定工具栏高度（默认 64）
      - ``gap``: 工具栏与标题之间的额外间距（默认 8）
      - ``behavior``: 滚动行为，``smooth``/``auto``（默认 ``smooth``）

    修复点：浏览器原生锚点跳转把元素顶边滚到视口顶部 (y=0)，
    固定工具栏会盖住标题。这里统一减去工具栏高度与间距。
    """
    ctx = _as_ctx(ctx)
    toolbar_height = int(ctx.get("toolbar_height", 64))
    gap = int(ctx.get("gap", 8))
    element_top = int(ctx.get("element_top", 0))
    target = scroll_target(element_top, toolbar_height, gap)
    return {
        "ok": True,
        "element_top": element_top,
        "toolbar_height": toolbar_height,
        "gap": gap,
        # CSS 兜底：给目标元素设置 scroll-margin-top，等价于 JS 偏移
        "css": {"scroll-margin-top": f"{toolbar_height + gap}px"},
        "scroll_to": {"x": 0, "y": target, "behavior": ctx.get("behavior", "smooth")},
        "target_y": target,
    }


# ---------------------------------------------------------------------------
# 2. 位置按内容重算（图片异步加载导致高度变化）
# ---------------------------------------------------------------------------

def anc_recalc_after_load(ctx=None):
    """异步图片加载完成后重算锚点位置。

    上下文字段：
      - ``element_top``: 图片加载前记录的元素位置
      - ``toolbar_height`` / ``gap``: 同 :func:`anc_toolbar_offset`
      - ``images_before`` / ``images_after``: 图片加载前后布局信息列表，
        每项形如 ``{"top": 100, "height_before": 0, "height_after": 200}``
      - ``hash``: 当前哈希；图片位于目标之前才会推动目标下移

    修复点：初始跳转时图片还是零高，浏览器算出来的位置在图片撑开后
    全部失效。每张位于目标上方的图片，其高度增量都要补进目标位置，
    然后再次按工具栏偏移滚动（可用 ``ResizeObserver``/``load`` 事件触发）。
    """
    ctx = _as_ctx(ctx)
    toolbar_height = int(ctx.get("toolbar_height", 64))
    gap = int(ctx.get("gap", 8))
    before_top = int(ctx.get("element_top", 0))
    target_anchor = decode_fragment(_strip_hash(ctx.get("hash", "")))

    delta = 0
    image_deltas = []
    for img in ctx.get("images_after", []) or []:
        if not isinstance(img, dict):
            continue
        top = int(img.get("top", 0))
        h_before = int(img.get("height_before", 0))
        h_after = int(img.get("height_after", 0))
        d = h_after - h_before
        if d <= 0:
            continue
        # 只统计位于目标上方的图片：它撑开才会把目标往下推
        if top <= before_top:
            delta += d
            image_deltas.append({"top": top, "delta": d})

    new_top = before_top + delta
    target_y = scroll_target(new_top, toolbar_height, gap)
    return {
        "ok": True,
        "anchor": target_anchor,
        "element_top_before": before_top,
        "element_top_after": new_top,
        "height_delta": delta,
        "image_deltas": image_deltas,
        "recalc": True,
        "scroll_to": {"x": 0, "y": target_y, "behavior": "auto"},
        "target_y": target_y,
    }


# ---------------------------------------------------------------------------
# 3. 回退按恢复优先（浏览器前进后退）
# ---------------------------------------------------------------------------

def anc_back_restore(ctx=None):
    """前进/后退时的滚动位置决策：历史恢复优先于锚点跳转。

    上下文字段：
      - ``nav_type``: ``back_forward`` / ``reload`` / ``navigate``
      - ``history_scroll_y``: 历史记录里保存的滚动位置（``None`` 表示无记录）
      - ``anchor_scroll_y``: 本次锚点跳转想要落到的位置
      - ``hash``: 当前哈希

    修复点：锚点跳转写入的位置会覆盖浏览器 ``history.scrollRestoration``
    的恢复值，导致用户回退后停在中途。规则：

    1. ``back_forward`` 且存在历史保存位置 -> 恢复历史位置（优先）
    2. 有哈希锚点 -> 按锚点偏移跳转
    3. 否则回到顶部
    并把 ``scrollRestoration`` 置为 ``manual``，由本函数接管恢复逻辑。
    """
    ctx = _as_ctx(ctx)
    nav_type = ctx.get("nav_type", "navigate")
    history_y = ctx.get("history_scroll_y")
    anchor_y = ctx.get("anchor_scroll_y")
    hash_anchor = decode_fragment(_strip_hash(ctx.get("hash", "")))

    if nav_type == "back_forward" and history_y is not None:
        reason = "history-restore"
        y = int(history_y)
    elif hash_anchor:
        reason = "anchor"
        y = int(anchor_y) if anchor_y is not None else 0
    else:
        reason = "top"
        y = 0

    return {
        "ok": True,
        "nav_type": nav_type,
        "reason": reason,
        "restored": reason == "history-restore",
        "scroll_restoration": "manual",
        "anchor": hash_anchor,
        "scroll_to": {"x": 0, "y": y, "behavior": "auto"},
        "target_y": y,
    }


# ---------------------------------------------------------------------------
# 4. 链接按规范编码
# ---------------------------------------------------------------------------

def anc_link_encode(ctx=None):
    """锚点链接的规范编码与反解。

    上下文字段：
      - ``anchor``: 原始锚点文本（可含中文、空格）
      - ``href``: 待校验的链接（可选，给 ``href`` 时同时做校验）

    修复点：中文与空格在各浏览器/服务端编码不一致（``+`` vs ``%20``、
    双重编码、原始中文直出）会造成 hash 变了但 ``getElementById`` 找不到
    元素。统一：写入时 :func:`encode_fragment`，读取时
    :func:`decode_fragment`，链接与反解结果可往返。
    """
    ctx = _as_ctx(ctx)
    raw = ctx.get("anchor", "")
    encoded = encode_fragment(raw)
    decoded = decode_fragment(encoded)

    href = ctx.get("href")
    href_check = None
    if href is not None:
        href_anchor = decode_fragment(_strip_hash(href))
        canonical = "#" + encode_fragment(href_anchor)
        href_check = {
            "href": href,
            "decoded_anchor": href_anchor,
            "canonical_href": canonical,
            "valid": href_anchor == raw if raw else True,
        }

    return {
        "ok": True,
        "anchor": raw,
        "encoded": encoded,
        "href": "#" + encoded,
        "decoded": decoded,
        "roundtrip": decoded == str(raw),
        "href_check": href_check,
    }


# ---------------------------------------------------------------------------
# 5. 标识按唯一生成
# ---------------------------------------------------------------------------

def anc_id_unique(ctx=None):
    """为标题生成全页唯一的锚点标识。

    上下文字段：
      - ``headings``: 标题列表，字符串或 ``{"title": ..., "id": ...}``
      - ``existing_ids``: 页面中已占用的 id（可选）

    修复点：同名标题（如两个“概述”）产生重复 id，DOM 查找总命中第一个。
    生成时把已占用 id（含元素自带 id）纳入集合，冲突追加 ``-2/-3…``，
    并输出每个标题的 id 与重复计数，保证一一对应。
    """
    ctx = _as_ctx(ctx)
    headings = ctx.get("headings", []) or []
    used = set(ctx.get("existing_ids", []) or [])

    items, duplicates = [], []
    for h in headings:
        if isinstance(h, dict):
            title = h.get("title", "")
            preset = h.get("id")
        else:
            title, preset = h, None

        base = slugify(title)
        if preset and preset not in used:
            new_id = preset
        else:
            if preset and preset in used:
                duplicates.append(preset)
            new_id = unique_id(base, used)
        used.add(new_id)
        items.append({"title": title, "id": new_id})

    return {
        "ok": True,
        "items": items,
        "ids": [it["id"] for it in items],
        "duplicate_bases": sorted(set(duplicates)),
        "all_unique": len(set(it["id"] for it in items)) == len(items),
    }


# ---------------------------------------------------------------------------
# 6. 跳转按元素可见
# ---------------------------------------------------------------------------

def anc_element_visible(ctx=None):
    """在（可能重复的）候选元素中选第一个真正可见的跳转目标。

    上下文字段：
      - ``candidates``: 候选元素列表，每项 :func:`is_visible` 可判
      - ``toolbar_height`` / ``gap``: 选中后计算滚动偏移

    修复点：重复 id 下浏览器总跳第一个，而第一个可能是隐藏的目录占位
    节点。这里跳过不可见候选，选第一个可见元素；全部不可见时报告失败，
    交给 :func:`fallback_anchorjump` 兜底。
    """
    ctx = _as_ctx(ctx)
    candidates = ctx.get("candidates", []) or []
    toolbar_height = int(ctx.get("toolbar_height", 64))
    gap = int(ctx.get("gap", 8))

    chosen, chosen_index = None, -1
    for i, el in enumerate(candidates):
        if is_visible(el):
            chosen, chosen_index = el, i
            break

    if chosen is None:
        return {
            "ok": False,
            "reason": "no-visible-target",
            "candidate_count": len(candidates),
            "chosen_index": -1,
            "target_y": None,
            "scroll_to": None,
        }

    top = int(chosen.get("top", 0))
    target_y = scroll_target(top, toolbar_height, gap)
    return {
        "ok": True,
        "reason": "visible",
        "candidate_count": len(candidates),
        "chosen_index": chosen_index,
        "element": chosen,
        "target_y": target_y,
        "scroll_to": {"x": 0, "y": target_y, "behavior": "smooth"},
    }


# ---------------------------------------------------------------------------
# 生命周期：加载
# ---------------------------------------------------------------------------

def load_anchorjump(ctx=None):
    """页面加载入口：按导航类型决定恢复/锚点/回顶，并安排异步重算。

    综合 :func:`anc_back_restore`（恢复优先）、:func:`anc_toolbar_offset`
    （工具栏偏移）与 :func:`anc_recalc_after_load`（图片加载后重算）。
    """
    ctx = _as_ctx(ctx)
    nav = anc_back_restore(ctx)
    plan = {
        "ok": True,
        "phase": "load",
        "nav": nav,
        "scroll_restoration": "manual",
        "steps": [],
    }

    if nav["reason"] == "history-restore":
        plan["steps"].append({"action": "restore-history", "y": nav["target_y"]})
    elif nav["anchor"]:
        off = anc_toolbar_offset(ctx)
        plan["steps"].append({"action": "anchor-jump", "y": off["target_y"]})
    else:
        plan["steps"].append({"action": "top", "y": 0})

    # 图片等异步资源加载后重算（实际页面里挂在 load / ResizeObserver 上）
    if ctx.get("images_after"):
        recalc = anc_recalc_after_load(ctx)
        plan["recalc"] = recalc
        plan["steps"].append(
            {"action": "recalc-after-load", "y": recalc["target_y"],
             "height_delta": recalc["height_delta"]}
        )
    return plan


# ---------------------------------------------------------------------------
# 生命周期：构建注册表
# ---------------------------------------------------------------------------

def build_anchorjump(ctx=None):
    """从标题构建锚点注册表：唯一 id + 规范 href + 可见性。"""
    ctx = _as_ctx(ctx)
    id_plan = anc_id_unique(ctx)
    elements = ctx.get("elements", []) or []
    visible_by_id = {
        el.get("id"): is_visible(el)
        for el in elements
        if isinstance(el, dict) and el.get("id")
    }

    registry = []
    for it in id_plan["items"]:
        registry.append({
            "title": it["title"],
            "id": it["id"],
            "href": "#" + encode_fragment(it["id"]),
            "visible": visible_by_id.get(it["id"], True),
        })

    return {
        "ok": True,
        "phase": "build",
        "registry": registry,
        "all_unique": id_plan["all_unique"],
        "duplicate_bases": id_plan["duplicate_bases"],
    }


# ---------------------------------------------------------------------------
# 生命周期：渲染
# ---------------------------------------------------------------------------

def render_anchorjump(ctx=None):
    """把注册表渲染成目录 HTML 片段与目标元素的 scroll-margin CSS。

    输出做了 HTML 转义；不可见条目保留但标注 ``is-hidden``，
    由 :func:`anc_element_visible` 在跳转时跳过。
    """
    ctx = _as_ctx(ctx)
    built = ctx.get("registry")
    if built is None:
        built = build_anchorjump(ctx)
    registry = built["registry"] if isinstance(built, dict) else built

    toolbar_height = int(ctx.get("toolbar_height", 64))
    gap = int(ctx.get("gap", 8))
    offset = toolbar_height + gap

    lis = []
    for item in registry:
        title = str(item.get("title", ""))
        href = item.get("href") or "#" + encode_fragment(item.get("id", ""))
        hidden = "" if item.get("visible", True) else ' class="is-hidden" aria-hidden="true"'
        lis.append(
            f'<li{hidden}><a href="{href}">{_escape_html(title)}</a></li>'
        )
    toc = "<nav class=\"anchor-toc\"><ul>" + "".join(lis) + "</ul></nav>"

    # CSS 兜底：即使 JS 滚动失败，浏览器原生跳转也会留出工具栏空间
    css = (
        ".anchor-toc ul{list-style:none;margin:0;padding:0}\n"
        f"{', '.join('#' + _css_escape(it['id']) for it in registry)}"
        "{" + f"scroll-margin-top:{offset}px" + "}"
    ) if registry else ""

    return {"ok": True, "phase": "render", "toc_html": toc, "css": css, "count": len(registry)}


def _escape_html(s):
    return (
        str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        .replace('"', "&quot;").replace("'", "&#39;")
    )


def _css_escape(identifier):
    """id 选择符转义：非字母数字/中文/连字符的字符加反斜杠。"""
    out = []
    for ch in str(identifier):
        if ch.isalnum() or "一" <= ch <= "鿿" or ch in "-_":
            out.append(ch)
        else:
            out.append("\\" + ch)
    return "".join(out)


# ---------------------------------------------------------------------------
# 生命周期：校验
# ---------------------------------------------------------------------------

def validate_anchorjump(ctx=None):
    """校验目录链接与目标注册表是否一一可达。"""
    ctx = _as_ctx(ctx)
    built = ctx.get("registry")
    if built is None:
        built = build_anchorjump(ctx)
    registry = built["registry"] if isinstance(built, dict) else built
    ids = {it["id"] for it in registry}

    errors, warnings, checked = [], [], 0
    for link in ctx.get("links", []) or []:
        if not isinstance(link, dict):
            continue
        checked += 1
        raw_fragment = _strip_hash(link.get("href", ""))
        decoded = decode_fragment(raw_fragment)
        canonical = "#" + encode_fragment(decoded)
        if link.get("href") != canonical:
            errors.append({
                "type": "non-canonical-encoding",
                "href": link.get("href"),
                "canonical": canonical,
            })
        if decoded not in ids:
            errors.append({"type": "dangling-anchor", "href": link.get("href"), "id": decoded})

    if len(ids) != len(registry):
        errors.append({"type": "duplicate-id"})
    for it in registry:
        if not it.get("visible", True):
            warnings.append({"type": "hidden-target", "id": it["id"]})

    return {
        "ok": not errors,
        "phase": "validate",
        "checked": checked,
        "errors": errors,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 生命周期：度量
# ---------------------------------------------------------------------------

def metrics_anchorjump(ctx=None):
    """汇总锚点体系的健康度量，供监控/报表使用。"""
    ctx = _as_ctx(ctx)
    built = ctx.get("registry")
    if built is None:
        built = build_anchorjump(ctx)
    registry = built["registry"] if isinstance(built, dict) else built

    total = len(registry)
    hidden = sum(1 for it in registry if not it.get("visible", True))
    duplicate_bases = built.get("duplicate_bases", []) if isinstance(built, dict) else []

    validation = validate_anchorjump({**ctx, "registry": registry})
    offset = anc_toolbar_offset(ctx)
    return {
        "ok": True,
        "phase": "metrics",
        "total_anchors": total,
        "visible_anchors": total - hidden,
        "hidden_anchors": hidden,
        "duplicate_count": len(duplicate_bases),
        "invalid_links": len(validation["errors"]),
        "toolbar_offset": offset["toolbar_height"] + offset["gap"],
        "healthy": total > 0 and not validation["errors"] and hidden == 0,
    }


# ---------------------------------------------------------------------------
# 生命周期：审计（六类修复逐项检查）
# ---------------------------------------------------------------------------

def audit_anchorjump(ctx=None):
    """对六类问题逐项审计，返回每项是否已修复及证据。"""
    ctx = _as_ctx(ctx)
    checks = []

    off = anc_toolbar_offset(ctx)
    checks.append({
        "rule": "scroll-with-toolbar-offset",
        "passed": off["target_y"] == scroll_target(
            int(ctx.get("element_top", 0)),
            int(ctx.get("toolbar_height", 64)),
            int(ctx.get("gap", 8)),
        ),
        "evidence": off["css"],
    })

    recalc = anc_recalc_after_load(ctx)
    checks.append({
        "rule": "recalc-after-async-load",
        "passed": (not ctx.get("images_after")) or recalc["recalc"],
        "evidence": {"height_delta": recalc["height_delta"]},
    })

    back = anc_back_restore(ctx)
    checks.append({
        "rule": "history-restore-first",
        "passed": back["scroll_restoration"] == "manual" and (
            back["reason"] != "history-restore" or back["restored"]
        ),
        "evidence": {"reason": back["reason"]},
    })

    enc = anc_link_encode(ctx)
    checks.append({
        "rule": "canonical-link-encoding",
        "passed": enc["roundtrip"] and " " not in enc["href"],
        "evidence": {"href": enc["href"]},
    })

    uid = anc_id_unique(ctx)
    checks.append({
        "rule": "unique-anchor-id",
        "passed": uid["all_unique"],
        "evidence": {"ids": uid["ids"]},
    })

    vis = anc_element_visible(ctx)
    checks.append({
        "rule": "jump-to-visible-element",
        "passed": (not ctx.get("candidates")) or vis["ok"],
        "evidence": {"chosen_index": vis["chosen_index"]},
    })

    return {
        "ok": all(c["passed"] for c in checks),
        "phase": "audit",
        "checks": checks,
        "failed_rules": [c["rule"] for c in checks if not c["passed"]],
    }


# ---------------------------------------------------------------------------
# 生命周期：兜底
# ---------------------------------------------------------------------------

def fallback_anchorjump(ctx=None):
    """锚点跳转失败时的分级兜底。

    顺序：可见元素精确跳转 -> 文本模糊匹配 -> 顶部安全位置，
    每一级都带上工具栏偏移，绝不把标题滚到工具栏底下。
    """
    ctx = _as_ctx(ctx)
    vis = anc_element_visible(ctx)
    if vis["ok"]:
        return {"ok": True, "phase": "fallback", "level": "exact", **vis}

    wanted = decode_fragment(_strip_hash(ctx.get("hash", ctx.get("anchor", "")))).lower()
    for el in ctx.get("candidates", []) or []:
        if isinstance(el, dict) and wanted and wanted in str(el.get("title", "")).lower():
            y = scroll_target(int(el.get("top", 0)),
                              int(ctx.get("toolbar_height", 64)), int(ctx.get("gap", 8)))
            return {"ok": True, "phase": "fallback", "level": "text-match",
                    "element": el, "target_y": y,
                    "scroll_to": {"x": 0, "y": y, "behavior": "smooth"}}

    # 最后一级：不滚动到未知位置，停在工具栏下方的安全点
    safe_y = int(ctx.get("toolbar_height", 64)) + int(ctx.get("gap", 8))
    return {
        "ok": False,
        "phase": "fallback",
        "level": "safe-top",
        "reason": vis["reason"],
        "target_y": safe_y,
        "scroll_to": {"x": 0, "y": safe_y, "behavior": "auto"},
    }


# ---------------------------------------------------------------------------
# 生命周期：确定性
# ---------------------------------------------------------------------------

def determinism_anchorjump(ctx=None):
    """同一上下文多次计算必须得到完全一致的结果（重放/SSR 水合前提）。"""
    ctx = _as_ctx(ctx)
    producers = {
        "offset": anc_toolbar_offset,
        "recalc": anc_recalc_after_load,
        "back": anc_back_restore,
        "encode": anc_link_encode,
        "id": anc_id_unique,
        "visible": anc_element_visible,
        "build": build_anchorjump,
    }
    runs = {}
    for name, fn in producers.items():
        runs[name] = [fn(ctx), fn(dict(ctx))]

    stable = {
        name: first == second
        for name, (first, second) in runs.items()
    }
    return {
        "ok": all(stable.values()),
        "phase": "determinism",
        "stable": stable,
        "unstable": [name for name, ok in stable.items() if not ok],
    }


# ---------------------------------------------------------------------------
# 生命周期：事件重放
# ---------------------------------------------------------------------------

def replay_anchorjump(ctx=None):
    """重放用户事件序列，产出每一步的滚动位置，用于复现线上问题。

    事件类型：
      - ``{"type": "init", ...}``: 初始化工具栏/历史
      - ``{"type": "click", "href": "#中文 标题"}``: 点击目录
      - ``{"type": "image-loaded", "images_after": [...]}``: 图片异步加载
      - ``{"type": "back"}`` / ``{"type": "forward"}``: 前进后退
      - ``{"type": "reload"}``: 刷新
    """
    ctx = _as_ctx(ctx)
    events = ctx.get("events", []) or []
    elements = {el.get("id"): el for el in ctx.get("elements", []) or []
                if isinstance(el, dict) and el.get("id")}

    toolbar_height = int(ctx.get("toolbar_height", 64))
    gap = int(ctx.get("gap", 8))
    stack = [{"hash": "", "scroll_y": 0}]   # 历史栈
    pointer = 0                              # 当前历史条目下标
    current_hash = ""
    trace = []

    def _resolve(anchor):
        """按解码后的 id 找元素，再在同 id 候选里选第一个可见的。"""
        decoded = decode_fragment(anchor)
        same_id = [el for el in elements.values() if el.get("id") == decoded]
        pick = anc_element_visible({
            "candidates": same_id,
            "toolbar_height": toolbar_height,
            "gap": gap,
        })
        return decoded, pick

    for ev in events:
        if not isinstance(ev, dict):
            continue
        kind = ev.get("type")

        if kind == "init":
            toolbar_height = int(ev.get("toolbar_height", toolbar_height))
            gap = int(ev.get("gap", gap))
            if ev.get("hash"):
                current_hash = _strip_hash(ev["hash"])
                stack[0]["hash"] = current_hash
            trace.append({"event": kind, "y": 0, "hash": current_hash})

        elif kind == "click":
            anchor = _strip_hash(ev.get("href", ""))
            decoded, pick = _resolve(anchor)
            current_hash = anchor
            pointer += 1
            stack = stack[:pointer]
            stack.append({"hash": anchor, "scroll_y": None})
            if pick["ok"]:
                y = pick["target_y"]
                status = "jumped"
            else:
                fb = fallback_anchorjump({
                    "hash": anchor, "anchor": decoded,
                    "candidates": list(elements.values()),
                    "toolbar_height": toolbar_height, "gap": gap,
                })
                y = fb["target_y"]
                status = "fallback:" + fb["level"]
            stack[pointer]["scroll_y"] = y
            trace.append({"event": "click", "anchor": decoded, "y": y, "status": status})

        elif kind == "image-loaded":
            # 以当前元素位置为基准，把图片高度增量补进去再偏移
            anchor_decoded, pick = _resolve(current_hash)
            base_top = pick["element"].get("top", 0) if pick["ok"] else 0
            recalc = anc_recalc_after_load({
                "hash": "#" + current_hash,
                "element_top": base_top,
                "images_after": ev.get("images_after", []),
                "toolbar_height": toolbar_height,
                "gap": gap,
            })
            y = recalc["target_y"]
            if stack:
                stack[pointer]["scroll_y"] = y
            trace.append({
                "event": "image-loaded", "height_delta": recalc["height_delta"],
                "y": y, "recalc": True,
            })

        elif kind in ("back", "forward"):
            target = pointer - 1 if kind == "back" else pointer + 1
            if 0 <= target < len(stack):
                pointer = target
                entry = stack[pointer]
                current_hash = entry["hash"]
                decision = anc_back_restore({
                    "nav_type": "back_forward",
                    "history_scroll_y": entry["scroll_y"],
                    "hash": "#" + entry["hash"],
                })
                trace.append({
                    "event": kind, "y": decision["target_y"],
                    "hash": entry["hash"], "reason": decision["reason"],
                })
            else:
                trace.append({"event": kind, "y": None, "status": "boundary"})

        elif kind == "reload":
            entry = stack[pointer]
            decision = anc_back_restore({
                "nav_type": "reload",
                "history_scroll_y": entry["scroll_y"],
                "anchor_scroll_y": entry["scroll_y"],
                "hash": "#" + entry["hash"],
            })
            trace.append({
                "event": "reload", "y": decision["target_y"],
                "reason": decision["reason"], "hash": entry["hash"],
            })

    return {
        "ok": True,
        "phase": "replay",
        "final_pointer": pointer,
        "history": stack,
        "trace": trace,
        "final_y": trace[-1]["y"] if trace else 0,
    }
