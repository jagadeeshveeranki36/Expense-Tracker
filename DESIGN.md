# Design System (`DESIGN.md`) — Expense Tracker

> Visual architecture and refinement pass structured with the **Unslop** (`https://github.com/heydamir/unslop`) methodology by **Damir Sokolovsky** (licensed under **CC BY 4.0**).

## 1. Visual Direction

- **Product**: Multi-currency personal expense ledger for individuals tracking everyday spending across currencies and up to five separate bank wallets.
- **Character**: Steady, tactile, matter-of-fact.
- **World**: Archival paper (`#FFFFFF` / `#F4F6F8`) & dark graphite (`#0A1117` / `#111A22`) neutral ramp, ocean-teal (`#0B6E6E` light / `#2DD4BF` dark) reserved strictly for primary actions, active navigation, and the lead data series; warm brass/amber reserved for rare caution/highlight accents.
- **Moments**:
  1. Landing Hero (`templates/index.html`) — asymmetric 5/7 split displaying a real `EUR → USD` multi-currency ledger preview on a neutral canvas.
  2. Insights & Monthly Budgets (`templates/reports.html`) — primary `340px` daily spending trend line chart (`#lineDailyChart`, 8 columns) paired with a zero-gap category share ring (`#pieCategoryChart`, 4 columns), followed by the six-month bar comparison.
- **Signature**: Tabular-numeral ledger figures (`JetBrains Mono` & tabular `DM Sans`), hairline borders (`10%` ramp ink opacity), compact keyboard hints (`/` search, `Esc` close), zero floating orbs/glows, and zero decorative icon tiles inside KPI cards.
- **Theme Behavior**: Respects `prefers-color-scheme` on first visit, persists user override via `localStorage`, and synchronizes both `data-theme` and Bootstrap's `data-bs-theme` (`static/js/theme.js`).

---

## 2. Typography & Spacing Rhythm (`4px` Base Unit)

| Role | Family | Weights | File in `static/fonts/` | Rules |
| --- | --- | --- | --- | --- |
| Headings & KPI Figures | `Sora` | `400`, `500`, `600` | `sora-var.woff2` (preloaded) | `-0.02em` tracking, `font-display: swap`, no heavy `700`+ weight |
| Body & UI Controls | `DM Sans` | `400`, `500`, `600` | `dm-sans-var.woff2` (preloaded) | `16px` (`1rem`) minimum body, `1.55` line-height, sentence case |
| Ledger & Keycaps | `JetBrains Mono` | `400`, `500`, `600` | `jetbrains-mono-var.woff2` | Applied to `.ledger-amount`, `.num-tabular`, `<kbd>` |

- Spacing scale built on `4px` increments: `256px` sidebar, `64px` topbar, `36px` sidebar navigation rows (`24px` top / `8px` bottom section label margins), `40px` standard controls / `.form-select` (`36px` compact, `44px` auth inputs), `20px–24px` card padding.
- Small text is floored at `0.78125rem` (`12.5px`) minimum without uppercase transform or negative tracking.

---

## 3. Design Tokens

### Light Theme (`:root`, `[data-theme="light"]`, `[data-bs-theme="light"]`)
| Token | Value | Usage |
| --- | --- | --- |
| `--bg` | `#F4F6F8` | Page canvas |
| `--surface` | `#FFFFFF` | Cards, sidebar, inputs, modals |
| `--surface-sunken` | `#EBEFF3` | Table headers, wells, sunken sub-cards |
| `--text` | `#0B1620` | Primary copy & headings |
| `--text-2` | `#334455` | Secondary copy, nav links, form labels |
| `--text-muted` | `#4B5B6B` | Muted hints, timestamps, axis ticks |
| `--accent` | `#0B6E6E` | Primary buttons, links, active nav text |
| `--accent-hover` | `#095A5A` | Primary hover state |
| `--accent-on` | `#FFFFFF` | Text on `--accent` / `--accent-hover` |
| `--accent-tint` | `#E3F3F2` | Subtle active nav fill |
| `--gold` | `#8A5A00` | Warm caution/emphasis accent |
| `--gold-tint` | `#FFF3DC` | Warm emphasis fill |
| `--success-text` / `--success-tint` | `#14663B` / `#E6F4EC` | Safe budget / positive states |
| `--danger-text` / `--danger-tint` | `#B42318` / `#FDECEA` | Overspend / error states |
| `--danger-solid` / `--danger-solid-on` | `#B42318` / `#FFFFFF` | Destructive CTA buttons |
| `--warning-text` / `--warning-tint` | `#8A4B05` / `#FFF3DC` | Near-limit / warning states |
| `--info-text` / `--info-tint` | `#1D4F91` / `#E8F0FB` | Informational states |
| `--border-control` | `#76869A` | Inputs, selects, outlined buttons, checkboxes |
| `--border-subtle` | `rgba(11, 22, 32, 0.10)` | Card dividers & table hairlines |
| `--focus-ring` | `#0B6E6E` | `2px solid` + `2px offset` focus outline |

### Dark Theme (`[data-theme="dark"]`, `[data-bs-theme="dark"]`)
| Token | Value | Usage |
| --- | --- | --- |
| `--bg` | `#0A1117` | Page canvas |
| `--surface` | `#111A22` | Cards, sidebar, inputs |
| `--surface-raised` | `#18242E` | Modals, dropdowns |
| `--surface-sunken` | `#0D161E` | Table headers & recessed wells |
| `--text` | `#E8EEF3` | Primary copy & headings |
| `--text-2` | `#B4C0CC` | Secondary copy, nav links, labels |
| `--text-muted` | `#8FA0B0` | Muted hints, timestamps, axis ticks |
| `--accent` | `#2DD4BF` | Primary buttons, links, active nav |
| `--accent-hover` | `#5EEAD4` | Primary hover state |
| `--accent-on` | `#06201D` | Text on `--accent` / `--accent-hover` |
| `--accent-tint` | `rgba(45, 212, 191, 0.14)` | Subtle active nav fill |
| `--gold` | `#F2C14E` | Warm emphasis accent |
| `--gold-tint` | `rgba(242, 193, 78, 0.14)` | Gold badge fill |
| `--success-text` / `--success-tint` | `#4ADE80` / `rgba(74, 222, 128, 0.14)` | Safe / positive states |
| `--danger-text` / `--danger-tint` | `#FF8A80` / `rgba(255, 138, 128, 0.14)` | Overspend / error states |
| `--danger-solid` / `--danger-solid-on` | `#B42318` / `#FFFFFF` | Destructive CTA buttons |
| `--warning-text` / `--warning-tint` | `#FBBF24` / `rgba(251, 191, 36, 0.14)` | Near-limit / warning states |
| `--info-text` / `--info-tint` | `#7CB4FF` / `rgba(124, 180, 255, 0.14)` | Informational states |
| `--border-control` | `#65798C` | Inputs, selects, outlined buttons, checkboxes |
| `--border-subtle` | `rgba(232, 238, 243, 0.10)` | Card dividers & table hairlines |
| `--focus-ring` | `#2DD4BF` | `2px solid` + `2px offset` focus outline |

---

## 4. Chart Hierarchy (`static/js/charts.js`)

| Series | Token | Light Mode | Dark Mode |
| --- | --- | --- | --- |
| Primary / Expenses | `--chart-1` | `#0B6E6E` | `#2DD4BF` |
| Secondary / Highlight | `--chart-2` | `#8A5A00` | `#F2C14E` |
| Tertiary | `--chart-3` | `#1D4F91` | `#7CB4FF` |
| Quaternary | `--chart-4` | `#7A3E7A` | `#D6A2D6` |
| Neutral / Income Comparison | `--chart-5` | `#4B5B6B` | `#8FA0B0` |

- `pieCategoryChart` filters out zero-spend categories so a single-category month renders a closed 100% ring without a notch gap.
- All charts use concise `220ms` ease-out transitions (`0ms` under `prefers-reduced-motion`) and redraw automatically on `themeChanged`.

---

## 5. Motion & Contrast Gates

- Single easing curve `--ease: cubic-bezier(0.22, 1, 0.36, 1)` across transitions (`6px` reveal, `0.98` button press). Removed continuous float loops, 3D WebGL/canvas tilt, and mid-load KPI number tweening so financial totals are accurate immediately.
- Category selectors (`utils/finance.py`) use plain text labels without decorative emojis (`Food`, `Travel`, etc.), and PDF (`(11, 110, 110)`) / Excel (`#0B6E6E`) exports share the primary `--accent` color. Error states include dedicated Unslop views for `404`, `429`, and `500` (`templates/errors/`).
- Verified with `python scripts/check_contrast.py` (**57/57 PASS**): all text/background pairs `>= 5.29:1` (min `4.5:1`) and all control-border/surface pairs `>= 3.43:1` (min `3.0:1`).
