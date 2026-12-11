# Design System (`DESIGN.md`) — Expense Tracker

## 1. Visual Identity & Surfaces

- **Aesthetic**: Calm fintech workspace inspired by modern wealth ledgers — generous whitespace, crisp typography, tabular currency alignment, restrained teal accent (`#0B6E6E` light / `#2DD4BF` dark), and warm gold highlight accents (`#8A5A00` light / `#F2C14E` dark) used strictly for emphasis and badges.
- **Theme Behavior**: Respects `prefers-color-scheme` on first visit, persists user override via `localStorage`, and synchronizes both `data-theme` and Bootstrap's `data-bs-theme` attributes (`static/js/theme.js`).
- **Status Rule**: Status colors appear as **text only** in their `*-text` tokens and as **backgrounds only** in their `*-tint` tokens. Every status badge/alert includes an icon or label so meaning never relies on color alone.

---

## 2. Typography (Self-Hosted `.woff2`)

| Role | Family | Weights | File in `static/fonts/` | Rules |
| --- | --- | --- | --- | --- |
| Headings & KPI Figures | `Sora` | `600`, `700` | `sora-var.woff2` (preloaded) | `-0.025em` tracking, `font-display: swap` |
| Body & UI Controls | `DM Sans` | `400`, `500`, `600`, `700` | `dm-sans-var.woff2` (preloaded) | `16px` (`1rem`) minimum body, `1.55` line-height, `tabular-nums` on `.num-tabular` |
| Ledger & Code Columns | `JetBrains Mono` | `400`, `500`, `600` | `jetbrains-mono-var.woff2` | Applied to `.ledger-amount`, `<kbd>`, `.captcha-label`, `.font-mono` |

- Small helper text (`small`, `.small`, `.form-text`, `.kpi-label`, `.badge`) is floored at `0.78125rem` (`12.5px`) minimum and uses `--text-muted` or darker.

---

## 3. Design Tokens

### Light Theme (`:root`, `[data-theme="light"]`, `[data-bs-theme="light"]`)
| Token | Value | Usage |
| --- | --- | --- |
| `--bg` | `#F4F6F8` | Page canvas |
| `--surface` | `#FFFFFF` | Cards, sidebar, inputs, modals |
| `--surface-sunken` | `#EBEFF3` | Table headers, wells, subtle hover rows |
| `--text` | `#0B1620` | Primary copy & headings |
| `--text-2` | `#334455` | Secondary copy, nav links, form labels |
| `--text-muted` | `#4B5B6B` | Muted hints, timestamps, axis ticks |
| `--accent` | `#0B6E6E` | Primary buttons, links, active nav |
| `--accent-hover` | `#095A5A` | Primary hover state |
| `--accent-on` | `#FFFFFF` | Text on `--accent` / `--accent-hover` |
| `--accent-tint` | `#E3F3F2` | Subtle accent pill / active nav fill |
| `--gold` | `#8A5A00` | Highlights & premium badges |
| `--gold-tint` | `#FFF3DC` | Warm gold badge fill |
| `--success-text` / `--success-tint` | `#14663B` / `#E6F4EC` | Safe budget / positive states |
| `--danger-text` / `--danger-tint` | `#B42318` / `#FDECEA` | Overspend / error states |
| `--danger-solid` / `--danger-solid-on` | `#B42318` / `#FFFFFF` | Destructive CTA buttons |
| `--warning-text` / `--warning-tint` | `#8A4B05` / `#FFF3DC` | Near-limit / caution states |
| `--info-text` / `--info-tint` | `#1D4F91` / `#E8F0FB` | Informational states |
| `--border-control` | `#76869A` | Inputs, selects, outlined buttons, checkboxes |
| `--border-subtle` | `#CBD5DE` | Card dividers & table hairlines |
| `--focus-ring` | `#0B6E6E` | `2px solid` + `2px offset` focus outline |

### Dark Theme (`[data-theme="dark"]`, `[data-bs-theme="dark"]`)
| Token | Value | Usage |
| --- | --- | --- |
| `--bg` | `#0A1117` | Page canvas |
| `--surface` | `#111A22` | Cards, sidebar, inputs |
| `--surface-raised` | `#18242E` | Modals, dropdowns, elevated bento panels |
| `--surface-sunken` | `#0D161E` | Table headers & recessed tracks |
| `--text` | `#E8EEF3` | Primary copy & headings |
| `--text-2` | `#B4C0CC` | Secondary copy, nav links, labels |
| `--text-muted` | `#8FA0B0` | Muted hints, timestamps, axis ticks |
| `--accent` | `#2DD4BF` | Primary buttons, links, active nav |
| `--accent-hover` | `#5EEAD4` | Primary hover state |
| `--accent-on` | `#06201D` | Text on `--accent` / `--accent-hover` |
| `--accent-tint` | `rgba(45, 212, 191, 0.14)` | Subtle accent pill / active nav fill |
| `--gold` | `#F2C14E` | Highlights & premium badges |
| `--gold-tint` | `rgba(242, 193, 78, 0.14)` | Gold badge fill |
| `--success-text` / `--success-tint` | `#4ADE80` / `rgba(74, 222, 128, 0.14)` | Safe / positive states |
| `--danger-text` / `--danger-tint` | `#FF8A80` / `rgba(255, 138, 128, 0.14)` | Overspend / error states |
| `--danger-solid` / `--danger-solid-on` | `#B42318` / `#FFFFFF` | Destructive CTA buttons |
| `--warning-text` / `--warning-tint` | `#FBBF24` / `rgba(251, 191, 36, 0.14)` | Near-limit / caution states |
| `--info-text` / `--info-tint` | `#7CB4FF` / `rgba(124, 180, 255, 0.14)` | Informational states |
| `--border-control` | `#65798C` | Inputs, selects, outlined buttons, checkboxes |
| `--border-subtle` | `rgba(148, 163, 184, 0.16)` | Card dividers & table hairlines |
| `--focus-ring` | `#2DD4BF` | `2px solid` + `2px offset` focus outline |

---

## 4. Chart Series Palette (Color-Blind Friendly + Pattern Support)

| Series | Token | Light Mode | Dark Mode |
| --- | --- | --- | --- |
| Primary / Teal | `--chart-1` | `#0B6E6E` | `#2DD4BF` |
| Secondary / Gold | `--chart-2` | `#8A5A00` | `#F2C14E` |
| Tertiary / Blue | `--chart-3` | `#1D4F91` | `#7CB4FF` |
| Quaternary / Plum | `--chart-4` | `#7A3E7A` | `#D6A2D6` |
| Neutral / Slate | `--chart-5` | `#4B5B6B` | `#8FA0B0` |

`static/js/charts.js` reads these tokens dynamically from `getComputedStyle(document.documentElement)`, applies diagonal/dot CanvasPatterns where slices are adjacent, and redraws automatically on `'themeChanged'`.

---

## 5. Verified WCAG 2.x Contrast Matrix

Generated by `python scripts/check_contrast.py` directly against `static/css/style.css` (all 57 checks pass: text `>= 4.5:1`, control borders `>= 3.0:1`):

| Theme | Foreground | Background | Ratio | Threshold | Result |
| --- | --- | --- | --- | --- | --- |
| Light | `--text` (`#0B1620`) | `--surface` (`#FFFFFF`) | `18.26:1` | `4.5:1` | PASS |
| Light | `--text` (`#0B1620`) | `--bg` (`#F4F6F8`) | `16.86:1` | `4.5:1` | PASS |
| Light | `--text` (`#0B1620`) | `--surface-sunken` (`#EBEFF3`) | `15.80:1` | `4.5:1` | PASS |
| Light | `--text-2` (`#334455`) | `--surface` (`#FFFFFF`) | `10.01:1` | `4.5:1` | PASS |
| Light | `--text-muted` (`#4B5B6B`) | `--surface` (`#FFFFFF`) | `6.98:1` | `4.5:1` | PASS |
| Light | `--text-muted` (`#4B5B6B`) | `--surface-sunken` (`#EBEFF3`) | `6.04:1` | `4.5:1` | PASS |
| Light | `--accent` (`#0B6E6E`) | `--surface` / `--accent-tint` | `6.05:1` / `5.29:1` | `4.5:1` | PASS |
| Light | `--accent-on` (`#FFFFFF`) | `--accent` / `--accent-hover` | `6.05:1` / `8.01:1` | `4.5:1` | PASS |
| Light | `--gold` (`#8A5A00`) | `--surface` / `--gold-tint` | `5.93:1` / `5.39:1` | `4.5:1` | PASS |
| Light | `--success-text` (`#14663B`) | `--surface` / `--success-tint` | `7.02:1` / `6.19:1` | `4.5:1` | PASS |
| Light | `--danger-text` (`#B42318`) | `--surface` / `--danger-tint` | `6.57:1` / `5.75:1` | `4.5:1` | PASS |
| Light | `--warning-text` (`#8A4B05`) | `--surface` / `--warning-tint` | `6.80:1` / `6.18:1` | `4.5:1` | PASS |
| Light | `--info-text` (`#1D4F91`) | `--surface` / `--info-tint` | `8.14:1` / `7.09:1` | `4.5:1` | PASS |
| Light | `--border-control` (`#76869A`) | `--surface` / `--bg` | `3.72:1` / `3.43:1` | `3.0:1` | PASS |
| Dark | `--text` (`#E8EEF3`) | `--bg` / `--surface` / `--surface-raised` | `16.24:1` / `15.03:1` / `13.49:1` | `4.5:1` | PASS |
| Dark | `--text-2` (`#B4C0CC`) | `--surface` / `--surface-raised` | `9.50:1` / `8.53:1` | `4.5:1` | PASS |
| Dark | `--text-muted` (`#8FA0B0`) | `--surface` / `--surface-raised` / `--surface-sunken` | `6.55:1` / `5.88:1` / `6.80:1` | `4.5:1` | PASS |
| Dark | `--accent` (`#2DD4BF`) | `--surface` / `--surface-raised` / `--accent-tint` | `9.44:1` / `8.48:1` / `7.14:1` | `4.5:1` | PASS |
| Dark | `--accent-on` (`#06201D`) | `--accent` / `--accent-hover` | `9.16:1` / `11.52:1` | `4.5:1` | PASS |
| Dark | `--gold` (`#F2C14E`) | `--surface` / `--gold-tint` | `10.47:1` / `7.84:1` | `4.5:1` | PASS |
| Dark | `--success-text` (`#4ADE80`) | `--surface` / `--success-tint` | `10.09:1` / `7.57:1` | `4.5:1` | PASS |
| Dark | `--danger-text` (`#FF8A80`) | `--surface` / `--danger-tint` | `7.70:1` / `6.10:1` | `4.5:1` | PASS |
| Dark | `--warning-text` (`#FBBF24`) | `--surface` / `--warning-tint` | `10.53:1` / `7.87:1` | `4.5:1` | PASS |
| Dark | `--info-text` (`#7CB4FF`) | `--surface` / `--info-tint` | `8.23:1` / `6.30:1` | `4.5:1` | PASS |
| Dark | `--border-control` (`#65798C`) | `--surface` / `--surface-raised` / `--bg` | `3.91:1` / `3.51:1` / `4.22:1` | `3.0:1` | PASS |
