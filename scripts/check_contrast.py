#!/usr/bin/env python3
"""
Verify WCAG 2.x contrast ratios directly against tokens declared in static/css/style.css.

Fails (exit code 1) if:
- Any text/background pair is below 4.5:1 (normal text AA threshold)
- Any UI control border/surface pair is below 3.0:1 (non-text contrast AA 1.4.11)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS_PATH = ROOT / "static" / "css" / "style.css"


def parse_color(raw: str) -> tuple[int, int, int, float]:
    val = raw.strip()
    if val.startswith("#"):
        hex_part = val[1:]
        if len(hex_part) == 3:
            hex_part = "".join(c * 2 for c in hex_part)
        r = int(hex_part[0:2], 16)
        g = int(hex_part[2:4], 16)
        b = int(hex_part[4:6], 16)
        return (r, g, b, 1.0)
    m = re.match(
        r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([0-9.]+)\s*)?\)",
        val,
        re.IGNORECASE,
    )
    if m:
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
        a = float(m.group(4)) if m.group(4) is not None else 1.0
        return (r, g, b, a)
    raise ValueError(f"Unsupported color syntax: {raw}")


def composite(fg: tuple[int, int, int, float], bg: tuple[int, int, int, float]) -> tuple[int, int, int]:
    a = fg[3]
    r = round(fg[0] * a + bg[0] * (1.0 - a))
    g = round(fg[1] * a + bg[1] * (1.0 - a))
    b = round(fg[2] * a + bg[2] * (1.0 - a))
    return (r, g, b)


def rel_luminance(rgb: tuple[int, int, int]) -> float:
    def channel(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(fg_raw: str, bg_raw: str, base_bg_raw: str | None = None) -> float:
    bg_rgba = parse_color(bg_raw)
    if bg_rgba[3] < 1.0:
        if not base_bg_raw:
            raise ValueError(f"Translucent background {bg_raw} requires base_bg_raw")
        bg_rgb = composite(bg_rgba, parse_color(base_bg_raw))
    else:
        bg_rgb = (bg_rgba[0], bg_rgba[1], bg_rgba[2])

    fg_rgba = parse_color(fg_raw)
    if fg_rgba[3] < 1.0:
        fg_rgb = composite(fg_rgba, (*bg_rgb, 1.0))
    else:
        fg_rgb = (fg_rgba[0], fg_rgba[1], fg_rgba[2])

    l1 = rel_luminance(fg_rgb)
    l2 = rel_luminance(bg_rgb)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def extract_theme_tokens(css_text: str) -> tuple[dict[str, str], dict[str, str]]:
    light_match = re.search(
        r":root[^{]*\{(.*?)\}",
        css_text,
        re.DOTALL,
    )
    dark_match = re.search(
        r"\[data-theme=\"dark\"\][^{]*\{(.*?)\}",
        css_text,
        re.DOTALL,
    )
    if not light_match or not dark_match:
        raise RuntimeError("Could not locate light :root or [data-theme=\"dark\"] token block in style.css")

    def parse_vars(block: str) -> dict[str, str]:
        out: dict[str, str] = {}
        for name, value in re.findall(r"(--[a-zA-Z0-9_-]+)\s*:\s*([^;]+);", block):
            out[name.strip()] = value.strip()
        return out

    return parse_vars(light_match.group(1)), parse_vars(dark_match.group(1))


def resolve_token(tokens: dict[str, str], expr: str) -> str:
    value = expr.strip()
    seen: set[str] = set()
    while value.startswith("var("):
        inner = value[4:-1].split(",", 1)[0].strip()
        if inner in seen or inner not in tokens:
            break
        seen.add(inner)
        value = tokens[inner].strip()
    return value


def main() -> int:
    css_text = CSS_PATH.read_text(encoding="utf-8")
    light, dark = extract_theme_tokens(css_text)

    checks = [
        # (theme_name, tokens, fg_var, bg_var, base_bg_var, min_ratio, kind)
        ("light", light, "--text", "--bg", None, 4.5, "text"),
        ("light", light, "--text", "--surface", None, 4.5, "text"),
        ("light", light, "--text", "--surface-sunken", None, 4.5, "text"),
        ("light", light, "--text-2", "--surface", None, 4.5, "text"),
        ("light", light, "--text-2", "--bg", None, 4.5, "text"),
        ("light", light, "--text-2", "--surface-sunken", None, 4.5, "text"),
        ("light", light, "--text-muted", "--surface", None, 4.5, "text"),
        ("light", light, "--text-muted", "--surface-sunken", None, 4.5, "text"),
        ("light", light, "--text-muted", "--bg", None, 4.5, "text"),
        ("light", light, "--accent", "--surface", None, 4.5, "text"),
        ("light", light, "--accent", "--bg", None, 4.5, "text"),
        ("light", light, "--accent", "--accent-tint", "--surface", 4.5, "text"),
        ("light", light, "--accent-on", "--accent", None, 4.5, "text"),
        ("light", light, "--accent-on", "--accent-hover", None, 4.5, "text"),
        ("light", light, "--gold", "--surface", None, 4.5, "text"),
        ("light", light, "--gold", "--gold-tint", "--surface", 4.5, "text"),
        ("light", light, "--success-text", "--surface", None, 4.5, "text"),
        ("light", light, "--success-text", "--success-tint", "--surface", 4.5, "text"),
        ("light", light, "--danger-text", "--surface", None, 4.5, "text"),
        ("light", light, "--danger-text", "--danger-tint", "--surface", 4.5, "text"),
        ("light", light, "--danger-solid-on", "--danger-solid", None, 4.5, "text"),
        ("light", light, "--warning-text", "--surface", None, 4.5, "text"),
        ("light", light, "--warning-text", "--warning-tint", "--surface", 4.5, "text"),
        ("light", light, "--info-text", "--surface", None, 4.5, "text"),
        ("light", light, "--info-text", "--info-tint", "--surface", 4.5, "text"),
        ("light", light, "--border-control", "--surface", None, 3.0, "border"),
        ("light", light, "--border-control", "--bg", None, 3.0, "border"),
        ("light", light, "--focus-ring", "--surface", None, 3.0, "border"),
        # Dark theme checks
        ("dark", dark, "--text", "--bg", None, 4.5, "text"),
        ("dark", dark, "--text", "--surface", None, 4.5, "text"),
        ("dark", dark, "--text", "--surface-raised", None, 4.5, "text"),
        ("dark", dark, "--text", "--surface-sunken", None, 4.5, "text"),
        ("dark", dark, "--text-2", "--surface", None, 4.5, "text"),
        ("dark", dark, "--text-2", "--surface-raised", None, 4.5, "text"),
        ("dark", dark, "--text-muted", "--surface", None, 4.5, "text"),
        ("dark", dark, "--text-muted", "--surface-raised", None, 4.5, "text"),
        ("dark", dark, "--text-muted", "--surface-sunken", None, 4.5, "text"),
        ("dark", dark, "--accent", "--surface", None, 4.5, "text"),
        ("dark", dark, "--accent", "--surface-raised", None, 4.5, "text"),
        ("dark", dark, "--accent", "--accent-tint", "--surface", 4.5, "text"),
        ("dark", dark, "--accent-on", "--accent", None, 4.5, "text"),
        ("dark", dark, "--accent-on", "--accent-hover", None, 4.5, "text"),
        ("dark", dark, "--gold", "--surface", None, 4.5, "text"),
        ("dark", dark, "--gold", "--gold-tint", "--surface", 4.5, "text"),
        ("dark", dark, "--success-text", "--surface", None, 4.5, "text"),
        ("dark", dark, "--success-text", "--success-tint", "--surface", 4.5, "text"),
        ("dark", dark, "--danger-text", "--surface", None, 4.5, "text"),
        ("dark", dark, "--danger-text", "--danger-tint", "--surface", 4.5, "text"),
        ("dark", dark, "--danger-solid-on", "--danger-solid", None, 4.5, "text"),
        ("dark", dark, "--warning-text", "--surface", None, 4.5, "text"),
        ("dark", dark, "--warning-text", "--warning-tint", "--surface", 4.5, "text"),
        ("dark", dark, "--info-text", "--surface", None, 4.5, "text"),
        ("dark", dark, "--info-text", "--info-tint", "--surface", 4.5, "text"),
        ("dark", dark, "--border-control", "--surface", None, 3.0, "border"),
        ("dark", dark, "--border-control", "--surface-raised", None, 3.0, "border"),
        ("dark", dark, "--border-control", "--bg", None, 3.0, "border"),
        ("dark", dark, "--focus-ring", "--surface", None, 3.0, "border"),
    ]

    failures = []
    print(f"{'Theme':<6} {'Kind':<7} {'Foreground':<18} {'Background':<18} {'Ratio':>7} {'Min':>5}  Status")
    print("-" * 78)
    for theme_name, tokens, fg_var, bg_var, base_var, min_ratio, kind in checks:
        fg_raw = resolve_token(tokens, tokens[fg_var])
        bg_raw = resolve_token(tokens, tokens[bg_var])
        base_raw = resolve_token(tokens, tokens[base_var]) if base_var else None
        ratio = contrast_ratio(fg_raw, bg_raw, base_raw)
        ok = ratio >= min_ratio
        status = "PASS" if ok else "FAIL"
        print(f"{theme_name:<6} {kind:<7} {fg_var:<18} {bg_var:<18} {ratio:>6.2f}:1 {min_ratio:>4.1f}  {status}")
        if not ok:
            failures.append((theme_name, fg_var, bg_var, ratio, min_ratio))

    if failures:
        print(f"\nFAILED: {len(failures)} contrast pair(s) below threshold.")
        return 1
    print(f"\nALL {len(checks)} CONTRAST CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
