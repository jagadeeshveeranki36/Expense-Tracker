# UI/UX Layer Audit — Expense Tracker (`ui-refresh` branch)

This audit covers **ONLY the UI layer** of `d:\Tissue\Expense-Tracker`: all 14 Jinja templates in `templates/`, all custom stylesheets and scripts in `static/`, and static asset usage. No backend files (`routes/`, `models/`, `forms/`, `utils/`, `config.py`, `app.py`, `database/`, `Dockerfile`, `docker-compose.yml`) were modified.

---

## 1. Critical Architectural & Runtime Findings

### 1.1 Root `index.html` and `static/js/app-local.js`
- **Status on `ui-refresh` (branched from `redesign-3d`)**: Neither root `index.html` nor `static/js/app-local.js` exists in the current working tree (they were removed in commit `23e302a` on `redesign-3d`).
- **Verification against `main`**: On `main`, `index.html` imports `static/js/app-local.js` at line 934, and zero Flask files (`app.py`, `routes/`) reference either file. It was an isolated static `localStorage` demo unrelated to Flask. Nothing needs to be kept or changed for Flask.

### 1.2 `frontend/dist/index.html` Shadowing Jinja Templates (Requires User Confirmation)
- In `routes/auth_routes.py`, `routes/dashboard_routes.py`, `routes/expense_routes.py`, `routes/report_routes.py`, and `app.py`, views call `utils/spa.py::render_spa_or_template()`.
- `spa_available()` returns `True` whenever `frontend/dist/index.html` exists on disk. Because `frontend/dist/` (gitignored) currently exists locally from the earlier React/Vite build, Flask serves the SPA bundle instead of `templates/*.html`.
- Removing gitignored `frontend/dist/` on disk (without touching any backend `.py` file) causes `spa_available()` to return `False` so Flask serves `templates/*.html` directly. Confirmation will be requested before removing `frontend/dist/` or before Step 5 verification.

### 1.3 Theme Attribute Mismatch (`theme.js` vs Bootstrap 5.3.3)
- `static/js/theme.js` reads/persists `localStorage` keys (`theme` / `et_theme`) and sets **only** `document.documentElement.setAttribute('data-theme', theme)`.
- It defaults to `'light'` without checking `window.matchMedia('(prefers-color-scheme: dark)')` on first visit.
- Bootstrap 5.3.3 reads `[data-bs-theme="light|dark"]` for `.dropdown-menu`, `.modal`, `.form-control`, `.form-select`, `.form-check-input`, `.btn-close`, `.accordion`, `.badge`, `.table`, etc. Because `data-bs-theme` is never set and Bootstrap CSS variables are not mapped to design tokens, Bootstrap components remain locked to Bootstrap's default light appearance even in dark mode.
- `theme.js` also sets inline icon colors `#fbbf24` / `#4f46e5` via `icon.style.color`.

### 1.4 Typography & Asset Findings
- Currently self-hosted in `static/vendor/fonts/`: `Inter` (`static/vendor/fonts/inter/`) and `Plus Jakarta Sans` (`static/vendor/fonts/jakarta/`), imported in `static/css/style.css`.
- `charts.js` hardcodes `'Inter'` in font configs; `burning-reveal.js` hardcodes `'Plus Jakarta Sans'`.
- Target fonts (`Sora` 600/700, `DM Sans` 400/500/600, and optional `JetBrains Mono` for ledger figures) are not yet self-hosted in `static/fonts/`.
- `app.py` sets a strict CSP (`font-src 'self' data:`, nonce-gated scripts), so all fonts in `static/fonts/` must be self-hosted `.woff2` files and all inline `<script>` tags in Jinja templates must carry `nonce="{{ csp_nonce }}"`.

---

## 2. Inventory of Pages & Interactive Components

### 2.1 Templates (`templates/`) — 14 Files
| Template | Role / Page | Key Interactive Components & Preserved Contracts |
| --- | --- | --- |
| `templates/base.html` | Global app shell (authenticated & visitor), CSS/JS/font loading, modals, toasts | Visitor navbar (`#features`, `#workflow`, `#faq`), `#sidebar-navigation`, `#sidebar-mobile-toggle`, `#sidebar-mobile-close`, `#theme-toggle-btn`, `#userDropdown` account switcher (`active_accounts`, `auth.switch_account`, `auth.login`, `auth.logout`, `auth.logout_all`), bottom mobile `.bottom-nav`, `#expenseModal` (`quick_expense_form`, `.live-currency-preview`), `#confirmDeleteModal` (`#confirm-delete-item-name`, `#confirm-delete-submit-btn`), `.toast-container-custom` (emoji icons `✅ ❌ 🚨 💡`), `<kbd>/</kbd>`, `<kbd>Esc</kbd>` |
| `templates/index.html` | Public marketing landing page | Hero CTA (`auth.register`, `auth.login`), floating preview mockup (`.hero-float`, contains emoji `✈️`), `#features` 6-card grid, `#workflow` 3-step cards, `#faq` Bootstrap `.accordion` (3 panels), footer links |
| `templates/login.html` | User sign-in (+ `add_account` multi-account login flow) | `.burning-login-stage`, `#burning-overlay` (`burning-reveal.js`), `.login-card-animated` (hardcoded dark/orange theme), `form.email`, `form.password`, `.password-toggle-btn`, `form.remember`, `_captcha.html`, link to `auth.register` *(note: currently missing link to `auth.forgot_password`)* |
| `templates/register.html` | User sign-up + live password checklist | Split layout (`.auth-split-card`, `.auth-brand-panel`), `username`, `email`, `bank_name`, `currency`, `#register-password`, `confirm_password`, `.password-toggle-btn`, `#strength-bar`, `#strength-text`, `.pwd-rule-list` (`data-rule="length\|upper\|lower\|number\|symbol"`), `_captcha.html`, link to `auth.login` |
| `templates/forgot_password.html` | Password reset request | Plain Bootstrap `.card`, `.form-control`, `.btn-primary`; `form.email`, `form.submit` |
| `templates/reset_password.html` | Token-based password reset | Plain Bootstrap `.card`, `.form-control`, `.btn-primary`; `form.password`, `form.confirm_password`, `form.submit` |
| `templates/dashboard.html` | Authenticated financial overview | Quick actions, overspend alert banner (`overspent_categories`), 4 `.kpi-card` tiles (`.animate-counter`), Category `.progress-custom` list + `.quick-budget-edit-btn` (`data-category`, `data-limit`), `#dashboard-quick-budget-form` (`#quick-budget-category`, `#quick-budget-limit`), Recent Transactions table + `.empty-state`, `.converter-grid` (`rates_updated_at`, `rates_source`), floating `.fab-btn` |
| `templates/expenses.html` | Full expense ledger, filters, CSV import, multi-format exports | `.summary-strip` (3 `.summary-metric` boxes), `csv_import_errors` warning table, `.date-preset-btn` (`data-preset="month\|30d\|year"`), `#ledger-filter-form` (`#client-live-search`, `#category-filter`, `#min-amount-filter`, `#max-amount-filter`, `#date-from-filter`, `#date-to-filter`, `#sort-filter`), CSV import (`expense.import_csv`, `expense.download_csv_template`), exports (`expense.export_csv`, `expense.export_excel`, `expense.export_pdf`), `.filter-chip` clear pills, `.table-custom` (`.expense-row`, `.expense-cat`, `.expense-desc`, `.delete-expense-form` `data-item-label`), pagination, inline `<script nonce="{{ csp_nonce }}">` |
| `templates/edit_expense.html` | Edit single transaction | Breadcrumb to `expense.list_expenses`, `#edit-expense-form` (`amount`, `currency`, `.live-currency-preview`, `category`, `description`, `date`, `submit`) |
| `templates/reports.html` | Analytics charts + Budgets management | `#reports-container`, 4 stat cards (`#stat-monthly-total`, `#stat-daily-average`, `#stat-highest-category`, `#stat-budget-remaining`), 3 Chart.js canvases (`#pieCategoryChart`, `#lineDailyChart`, `#barMonthlyChart`), `#budget-api-form` (`#budget-category`, `#budget-limit`), `#reports-budgets-list`, inline `<script nonce="{{ csp_nonce }}">` posting `/api/budgets` |
| `templates/profile.html` | Profile settings, avatar picker, password change, connected accounts, account deletion | 3 KPI summary cards, avatar preview (`#selected-avatar-display`, `#avatar_file`, `#profile_pic_input`, `.avatar-grid` presets `logo.png` + `avatar-1..6.svg`), personal/bank form (`#username-profile`, `#email-profile`, `#currency-profile`, `#bank_name-profile`), password change (`#current-password-profile`, `#password-profile`, `#strength-bar`, `#strength-text`, `.pwd-rule-list`), `active_accounts` switcher, Reference Rates (`rates_updated_at`), Danger Zone (`#deleteAccountCollapse`, `#delete-password-confirm`, `auth.delete_account`) *(note: lacks UI button for `auth.export_gdpr_data` if wanted)* |
| `templates/partials/_captcha.html` | Shared security challenge (Turnstile / hCaptcha / dev) | Turnstile widget, hCaptcha widget, or dev fallback (`.captcha-box-card`, `.captcha-label`, `.captcha-refresh-btn` `data-captcha-url`, `#security_answer`) |
| `templates/errors/404.html` | Not Found error page | Centered `.glass-card`, gradient `404` display text, back button |
| `templates/errors/500.html` | Server error page | Centered `.glass-card`, gradient `500` display text, back button |

### 2.2 Custom Static CSS & JS (`static/`)
| File | Size | Purpose |
| --- | --- | --- |
| `static/css/style.css` | 29,851 B | Core design tokens, layout shell, cards, buttons, tables, modals, auth screens, bottom nav, responsive rules |
| `static/css/animations.css` | 4,736 B | `heroFloat`, `fadeSlideUp`, `pulseGlow`, `emblemOrbitPulse`, `.auth-shimmer-bar`, `.btn-login-animated`, reduced-motion overrides |
| `static/js/theme.js` | 1,651 B | Theme initialization, toggle click listener, `localStorage` persistence, dispatches `themeChanged` |
| `static/js/charts.js` | 14,021 B | Fetches `/api/reports/summary` & `/api/budgets`, renders 3 Chart.js canvases + budget progress list + delete triggers, redraws on `themeChanged` |
| `static/js/main.js` | 20,318 B | Counter animations, button ripples, modal handlers, toast builder (currently uses emoji `✅ ❌ 🚨 💡`), avatar preset/upload preview, client search, password toggles & strength meter, live field validation, mobile sidebar toggle, captcha refresh, live currency preview, quick budget edit, `/` and `Esc` shortcuts |
| `static/js/burning-reveal.js` | 7,589 B | WebGL shader curtain reveal over `#burning-overlay` on login page (3.4s ember dissolve) |

Vendor assets (all local, no CDN): Bootstrap `5.3.3` (`bootstrap.min.css`, `bootstrap.bundle.min.js`), `bootstrap-icons.min.css` + `.woff/.woff2`, `chart.umd.min.js`.

---

## 3. Hardcoded Colors & Inline `style=""` Inventory

### 3.1 Hardcoded Colors in `static/css/style.css` & `static/css/animations.css`
- **Legacy `:root` (light)**: `#f4f7fb` (line 13), `#ffffff` (14, 16), `#f1f5f9` (15), `#e2e8f0` (17, `rgba(226, 232, 240, 0.9)` line 33), `rgba(148, 163, 184, 0.2)` (18), `#0f172a` (20), `#475569` (21), `#64748b` (22), indigo `#4f46e5` (24) & `#4338ca` (25), sky `#0ea5e9` (26), emerald `#10b981` (27), red `#ef4444` (28), amber `#f59e0b` (29), glass `rgba(255, 255, 255, 0.88)` (31), slate shadows `rgba(15, 23, 42, 0.04..0.1)` (35–38), `rgba(79, 70, 229, 0.16)` (39).
- **Legacy `[data-theme="dark"]`**: `#070b14` (47), `#0f172a` (48), `#1e293b` (49, 51), `#0b1120` (50), `rgba(148, 163, 184, 0.12)` (52), `#f8fafc` (54), `#cbd5e1` (55), `#94a3b8` (56), indigo `#6366f1` (58) & `#818cf8` (59), sky `#38bdf8` (60), `#34d399` (61), `#f87171` (62), `#fbbf24` (63), `rgba(15, 23, 42, 0.86)` (65), `rgba(51, 65, 85, 0.75)` (66), black shadows `rgba(0, 0, 0, 0.35..0.6)` (69–72), `rgba(99, 102, 241, 0.25)` (73).
- **Component & Auth Hardcodes (`style.css`)**:
  - Lines 122, 126, 160–161, 175, 216–224, 259, 364, 392, 417, 422, 427, 447–459, 473, 499, 547–549, 607, 635–678, 950, 974, 982, 1076, 1105, 1171, 1193, 1220, 1289: raw `rgba(79,70,229,...)`, `rgba(14,165,233,...)`, `rgba(239,68,68,...)`, `rgba(16,185,129,...)`, `#6366f1`, `#ffffff`, `white`, `rgba(15,23,42,0.55)`, `rgba(9,13,22,0.45)`.
  - Lines 707–846 (`.burning-login-stage` & `.login-card-animated`): hardcoded `#0a0a0a`, `#1a1a2e`, `#16213e`, `#ff6b35`, `#f7931e`, `#ffd700`, `#111827`, `#f8fafc`, `#e2e8f0`, `#64748b`, `#94a3b8`, `#ffffff`, `rgba(15, 20, 35, 0.84)`, `rgba(10, 14, 26, 0.78)`, `rgba(15, 23, 42, 0.95)` — forces dark orange ember styling instead of theme tokens.
  - Lines 899–909 (`.auth-brand-panel`): hardcoded `#312e81`, `#4f46e5`, `#0284c7`, `#ffffff`, `rgba(255, 255, 255, 0.86)`.
- **`static/css/animations.css`**: lines 39, 42, 45, 55, 102, 105, 116 (`#8b5cf6`), 126 (`#ffffff`), 162 — raw indigo/sky `rgba(...)` glows and violet accent.

### 3.2 Hardcoded Colors in JavaScript
- `static/js/theme.js`: `#fbbf24` (line 18), `#4f46e5` (line 21).
- `static/js/charts.js`:
  - `brandColors` array (lines 8–15): `#6366f1`, `#0ea5e9`, `#ec4899`, `#f59e0b`, `#8b5cf6`, `#ef4444`, `#10b981`, `#64748b`.
  - Grid/tick/border hardcodes: `#1e293b` / `#e2e8f0` (line 49), `#94a3b8` / `#475569` (line 50), `#cbd5e1` (lines 187–188), `#0f172a` / `#ffffff` (line 198).
  - Bar/line series hardcodes: `rgba(79, 70, 229, 0.85)` / `rgba(99, 102, 241, 1)` (lines 241–242), `rgba(56, 189, 248, ...)` / `rgba(79, 70, 229, ...)` (lines 289–293), `#38bdf8` / `#4f46e5` (lines 303, 305).
  - Font strings: `'Inter'` (instead of CSS token / `'DM Sans'`).
  - Inline HTML styles injected in `#reports-budgets-list` (lines 120, 137).
- `static/js/main.js`: `rgba(16, 185, 129, 0.15)` & `rgba(239, 68, 68, 0.15)` (lines 324, 327, 341, 344) for live form border feedback; emoji toast icons (`✅`, `❌`, `🚨`, `💡`).
- `static/js/burning-reveal.js`: `#0d111d` (line 98), `#ff7b3b` (line 101), canvas font `'Plus Jakarta Sans'`.

### 3.3 Hardcoded Colors & Inline `style=""` in Templates
- `templates/base.html`: inline styles on lines 62, 63, 67, 68, 69, 122, 182, 185, 190, 197, 205, 217, 234, 285 (`var(--text-primary)`, `var(--text-secondary)`, `var(--text-muted)`, `var(--brand-primary)`, `var(--border-color)`).
- `templates/index.html`: hardcoded colors on lines 12 (`rgba(79,70,229,0.09)` / `0.2`), 47 (`rgba(79,70,229,0.1)`), 128 (`rgba(79,70,229,0.1)`), 138 (`rgba(14,165,233,0.12)`), 148 (`rgba(16,185,129,0.12)`), 158 (`rgba(139,92,246,0.12)` & `#8b5cf6`), 168 (`rgba(245,158,11,0.12)`), 178 (`rgba(239,68,68,0.1)`); inline styles on lines 12, 16, 45, 47, 51, 63, 128, 138, 148, 158, 168, 178, 190, 199, 206, 213, 232, 234, 245, 247, 258, 260, 275, 278, 279.
- `templates/login.html`: hardcoded colors + inline styles on lines 26 (`rgba(255,107,53,0.16)`, `#ffd700`, `rgba(255,107,53,0.35)`), 35 (`rgba(255,255,255,0.72)`), 78 (`rgba(255,255,255,0.78)`), 80 (`rgba(255,255,255,0.58)`), 96 (`rgba(255,255,255,0.12)`), 97 (`rgba(255,255,255,0.7)`), 98 (`#ffd700`).
- `templates/register.html`: inline styles on lines 12, 112 (`var(--brand-primary)`).
- `templates/dashboard.html`: hardcoded colors on lines 33 (`rgba(239,68,68,0.06)`), 59 (`rgba(79,70,229,0.1)`), 74 (`rgba(14,165,233,0.12)`), 101 (`rgba(16,185,129,0.12)`), 124 (`rgba(239,68,68,0.1)`); inline styles on lines 14, 33, 59, 74, 101, 124, 159, 171, 179, 181, 183, 186, 194, 196, 282, 300, 307, 312.
- `templates/expenses.html`: hardcoded color on line 27 (`rgba(245,158,11,0.06)`); inline styles on lines 22, 27, 128, 243.
- `templates/edit_expense.html`: hardcoded color on line 20 (`rgba(79,70,229,0.1)`); inline styles on lines 19, 20.
- `templates/reports.html`: hardcoded colors on lines 20 (`rgba(79,70,229,0.1)`), 34 (`rgba(14,165,233,0.12)`), 48 (`rgba(245,158,11,0.12)`), 62 (`rgba(16,185,129,0.12)`); inline styles on lines 20, 34, 48, 62.
- `templates/profile.html`: hardcoded colors on lines 14 (`rgba(79,70,229,0.1)`), 25 (`rgba(16,185,129,0.12)`), 36 (`rgba(245,158,11,0.12)`), 232 (`rgba(239,68,68,0.03)`); inline styles on lines 14, 25, 36, 56, 66, 90, 106, 141, 194, 199, 203, 223, 232.
- `templates/errors/404.html` & `templates/errors/500.html`: inline gradient text fill (`--brand-primary`, `--brand-secondary`, `--brand-danger`, `--brand-warning`) on line 8.
- `templates/partials/_captcha.html`: inline style on line 17 (`color: var(--brand-primary);`).

---

## 4. Theme-Ignoring Bootstrap Utility Classes & Light-Mode Contrast Gaps

### 4.1 Bootstrap Utility Classes Found Across Templates, CSS & JS
- **`text-*` utilities (ignore custom `--text` / `--text-muted` / status tokens)**: `text-primary`, `text-secondary`, `text-muted`, `text-success`, `text-danger`, `text-warning`, `text-info`, `text-white`.
  - Used in: `base.html`, `index.html`, `login.html`, `register.html`, `forgot_password.html`, `reset_password.html`, `dashboard.html`, `expenses.html`, `edit_expense.html`, `reports.html`, `profile.html`, `404.html`, `500.html`, `charts.js`, `style.css`.
- **`bg-*-subtle` / `border-*-subtle` / `bg-*` / `border-*`**: `bg-primary`, `bg-danger`, `bg-success`, `bg-warning`, `bg-primary-subtle`, `bg-success-subtle`, `bg-danger-subtle`, `bg-info-subtle`, `border-primary`, `border-primary-subtle`, `border-danger`, `border-danger-subtle`, `border-warning-subtle`.
  - Used in: `base.html`, `index.html`, `register.html`, `dashboard.html`, `expenses.html`, `reports.html`, `profile.html`, `charts.js`, `main.js`.
- **Unthemed Bootstrap Components**:
  - `.btn-primary`, `.btn-danger`, `.btn-outline-secondary`, `.btn-outline-danger`, `.btn-close` (`base.html`, `dashboard.html`, `expenses.html`, `profile.html`, `forgot_password.html`, `reset_password.html`, `charts.js`).
  - `.dropdown`, `.dropdown-menu`, `.dropdown-header`, `.dropdown-divider`, `.dropdown-item`, `.dropdown-toggle` (`base.html`, `style.css`).
  - `.badge`, `<kbd>`, `.form-check`, `.form-check-input`, `.form-check-label`, `.accordion`, `.alert` (across templates & `charts.js`).

### 4.2 Existing Light-Mode Contrast & Legibility Issues
1. Current `--brand-success` (`#10b981`), `--brand-warning` (`#f59e0b`), and `--brand-secondary` (`#0ea5e9`) fail WCAG AA (`< 4.5:1`) when used as foreground text on `#FFFFFF` / `#F4F7FB`.
2. Legacy `--text-muted` (`#64748b`) + small helper text (`0.7rem`–`0.78rem`, `< 12.5px`) drops near/below contrast thresholds on tinted surfaces and looks washed out.
3. Legacy `--border-color` (`#e2e8f0`) gives ~1.25:1 against `#FFFFFF`, making inputs, checkboxes, and outlined buttons fail WCAG 1.4.11 non-text contrast (`>= 3:1`).
4. `.btn-close` and `.form-select` / `.form-check-input` SVG indicators do not invert reliably because `data-bs-theme` is unset.

---

## 5. Planned Next Step (Waiting for User Confirmation)

Per the workflow instructions: **Step 1 is complete**. Before starting **Step 2** (replacing design tokens, self-hosting `Sora` + `DM Sans` + `JetBrains Mono`, fixing `theme.js` for `data-theme` + `data-bs-theme`, writing `DESIGN.md` + contrast checker):
- Confirm removing gitignored `frontend/dist/` so Flask serves `templates/*.html` natively (instead of the React SPA build).
- Reply **`continue`** to proceed to Step 2.
