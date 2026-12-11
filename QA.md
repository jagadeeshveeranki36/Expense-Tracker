# QA & Verification Report (`ui-refresh` Branch)

Verification executed against the live Flask server (`http://127.0.0.1:5000`), `scripts/check_contrast.py`, `ruff`, `pytest`, Google Lighthouse Mobile audits, and interactive Chromium E2E flows across Light and Dark modes.

---

## 1. Automated Verification Gates

| Check | Result | Details |
| --- | --- | --- |
| `python scripts/check_contrast.py` | **PASS (57 / 57)** | All Light & Dark text/background pairs >= `5.29:1` (min `4.5:1`); all control-border/surface pairs >= `3.43:1` (min `3.0:1`). |
| `python -m ruff check .` | **PASS** | Zero lint violations across Python modules, routes, services, models, and tests. |
| `python -m pytest -q` | **PASS (22 / 22)** | Full suite passed covering auth, multi-account switching, currency conversion, budgets, CSV import row errors, CSV/Excel/PDF formula neutralization, Phase 2 features, and API permissions. |
| Lighthouse Mobile (`/`) | **PASS** | Performance **88** (`>= 85`), Accessibility **100** (`>= 95`), Best Practices **100**. |
| Lighthouse Mobile (`/auth/login`) | **PASS** | Performance **97** (`>= 85`), Accessibility **100** (`>= 95`), Best Practices **100**. |
| Lighthouse Mobile (`/auth/register`) | **PASS** | Performance **100** (`>= 85`), Accessibility **100** (`>= 95`), Best Practices **100**. |

---

## 2. Full Interactive Browser Verification Matrix

| Item | Page / Feature | Status | Observed Evidence |
| --- | --- | --- | --- |
| 1 & 2 | Landing Page (`/`), Visitor Navbar (`#features`, `#workflow`, `#faq`), Accordion & Theme Toggle | **PASS** | Smooth anchor scroll verified (`#features`, `#workflow`, `#faq`); `#faqTwo` expanded/collapsed cleanly; `#theme-toggle-btn` synced both `data-theme` and `data-bs-theme` (`dark` &harr; `light`) across reload. |
| 3 | Register (`/auth/register`) | **PASS** | Validation errors, live 5-rule `.pwd-rule-list` + `#strength-text`, show/hide password toggle, clean creation and redirect to `/auth/login` (no security captcha prompt). |
| 4 | Login (`/auth/login`) | **PASS** | Show/hide password toggle, `#remember` checkbox, sign-in redirect cleanly to `/dashboard` (HTTP 200, no security captcha prompt). |
| 5 & 6 | Sidebar, Mobile Nav, Account Switcher (`#userDropdown`) | **PASS** | Mobile drawer (`#sidebar-mobile-toggle`, `#sidebar-backdrop`, `#sidebar-mobile-close`) and `.bottom-nav` at `390px`; `Add Bank Account` (`/auth/login?add_account=1`, `/auth/register?add_account=1`), `2/5` account switching (`GET /auth/switch-account/<id>`), and `Sign Out All` POST verified cleanly. |
| 7 | Quick-Add Modal (`#expenseModal`) | **PASS** | Opened from topbar button, `.fab-btn` (1440px), and `.bottom-nav-add` (390px); closed via X, Cancel, `Escape`, and backdrop click; `.live-currency-preview` and submission verified. |
| 8 | Expenses Ledger (`/expenses/` & `/expenses/edit/<id>`) | **PASS** | `/` shortcut focused `#client-live-search`, `.date-preset-btn`, edit with `.live-currency-preview`, `qa_import.csv` row error report (Row 3 & Row 4), CSV/Excel/PDF exports (HTTP 200), `#confirmDeleteModal` Cancel + Confirm Delete verified. |
| 9 | Dashboard (`/dashboard`) | **PASS** | Topbar/profile avatars load cleanly (`avatar_url_path`), 4 KPI cards, category icons, 8-currency `.converter-grid`, quick budget edit, and **Monthly Budget Limit Exceeded** overspend banner verified in Light & Dark. |
| 10 | Reports & Budgets (`/reports/`) | **PASS** | `#pieCategoryChart`, `#lineDailyChart`, and `#barMonthlyChart` render cleanly and redraw on Dark &harr; Light toggle; creating, updating, and deleting budgets via `#budget-api-form` / `#reports-budgets-list` verified (HTTP 200). |
| 11 & 12 | Profile (`/auth/profile`), Toasts & 404 Page | **PASS** | Avatar preset selection, bank/currency update + live currency re-conversion, centered Bootstrap-Icon `.toast-custom` banners below topbar, and styled `404 Page Not Found` verified. |
| 13 | Console, Network & Overflow (`320, 390, 768, 1024, 1440px`) | **PASS** | `0` console errors, `0` failed requests (`status >= 400`), and `0` horizontal overflow across `320px`, `390px`, `768px`, `1024px`, and `1440px`. |

---

## 3. Fixes Applied During Live Production & E2E Hardening

1. Removed CAPTCHA / security verification prompts from [login.html](templates/login.html), [register.html](templates/register.html), [auth_routes.py](routes/auth_routes.py), [config.py](config.py), and [.env.example](.env.example).
2. Fixed Render/PostgreSQL production stability in [app.py](app.py) and [config.py](config.py): added `ProxyFix`, `postgres://` &rarr; `postgresql://` URI normalization, `pool_pre_ping=True` + `pool_recycle=280`, PostgreSQL advisory lock (`pg_advisory_lock`) around startup Alembic migrations, and `db.session.rollback()` + full traceback logging in `@app.errorhandler(500)`.
3. Fixed avatar path resolution (`avatar_url_path`) and `GET` account switcher links in [base.html](templates/base.html) and [profile.html](templates/profile.html).
4. Fixed `#budget-category` `<option>` values (`cat.name`) in [reports.html](templates/reports.html), `add_account=1` `{% block content %}` rendering in [login.html](templates/login.html) and [register.html](templates/register.html), and duplicate password error rendering in [register.html](templates/register.html).
5. Centered `.toast-container-custom` below the top header in [style.css](static/css/style.css) so toast notifications never overlap top-right account controls.
