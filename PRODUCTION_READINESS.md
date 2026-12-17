# Production Readiness Dossier (`PRODUCTION_READINESS.md`)

**Branch:** `audit/production-readiness` (branched from `redesign/unslop` `e50007f`)  
**Status:** **READY FOR PRODUCTION** *(pending explicit user approval to push, merge, and deploy; note local `docker build` is unexecuted on Windows due to no Docker Engine/WSL runtime and runs in CI)*

---

## 1. Phase-by-Phase Commits & Fixes Applied

1. **Phase 1 — Security Hardening (`86a8263` + `a06a057`)**
   - Configured environment-driven `TRUSTED_PROXY_COUNT` on `ProxyFix` (`1` in `ProductionConfig`), removed raw `X-Forwarded-For` spoofing in `get_client_ip()`.
   - Disabled wildcard CORS by default (`CORS_ORIGINS` env list).
   - Enforced CSRF token validation for cookie-authenticated `/api/v1/*` unsafe requests (`_protect_cookie_v1_mutations`), preserving Bearer JWT clients.
   - Added `extract_json_dict()` + finite amount guards (`allow_inf_nan=False`, `MAX_FINANCIAL_AMOUNT = 1_000_000_000.0`).
   - Escaped HTML email user fields, defaulted production cookies (`SESSION_COOKIE_SECURE` / `REMEMBER_COOKIE_SECURE`) to `true`, aligned password symbol checks across JS & Python, added `templates/errors/429.html` + `400`/`403` error handlers, padded formula sanitization, upgraded 6 vulnerable direct packages (`75` CVEs -> `0`), and pinned patched transitive runtime dependencies (`Werkzeug==3.1.9`, `urllib3==2.8.1`, `certifi==2026.11.20`, `idna==3.22`, `dnspython==2.9.2`, `tzdata==2026.6`).
2. **Phase 2 — Human-Written Code Quality (`e89c57c`)**
   - Deleted obsolete React/Vite SPA scaffolding (`utils/spa.py`, `/assets/<path>` handler, phantom SPA catch-alls in `routes/dashboard_routes.py`, and dead `check_budget_warning` / `CURRENCY_RATES`).
   - Deduplicated route/API validation (`_parse_body`, `_link_session_account`, `_pagination_args`, `_flash_budget_overrun`) and moved inline `#budget-api-form` JS from `templates/reports.html` into `static/js/charts.js`.
   - Repaired `.github/workflows/ci.yml` (contrast check, `ruff`, `mypy`, `pip-audit`, coverage pytest, and Docker build).
3. **Phase 3 — Financial Accuracy & Performance (`ae1fe1f`)**
   - Added `Decimal` `ROUND_HALF_UP` `round_money()` precision across dashboard, budgets, expenses, incomes, recurring transactions, and goals.
   - Fixed budget utilization & remaining-budget calculations strictly to budgeted categories.
   - Cut SQL queries (`_SlicePagination`, single-pass dashboard aggregates, 2-query 6-month reports), added 30s Redis retry backoff, deduplicated current-month budget overrun email alerts, and aligned PDF/Excel exports to `#0B6E6E`.
4. **Phase 4 & Deployment Preflight (`30295d2` + preflight hardening)**
   - Expanded `tests/test_security_and_financial_edge_cases.py` (**22 tests / 83% -> 34 tests / 90%** coverage, `0` skipped, `0` failed).
   - Added user-timezone-aware calendar reporting (`utils/finance.py::get_user_timezone`, `local_now`, `local_today`, `DEFAULT_TIMEZONE`, browser `et_tz` sync in `static/js/theme.js`, and `X-Timezone` support) so daily/monthly boundaries in `Asia/Kolkata` (`18:30:00 UTC` = `00:00:00 IST`) roll over accurately while DB `DateTime` columns remain stored in UTC.
   - Excluded `.agents/` (assistant skill docs/scripts, non-runtime) via `.gitignore` and added `.dockerignore` excluding `.git/`, `.agents/`, `.venv/`, local SQLite DBs, uploads, and caches.

---

## 2. Deployment Preflight Verification Results

- **Isolated Clean Venv (`preflight_venv`)**: Installed exact [requirements.txt](file:///d:/Tissue/Expense-Tracker/requirements.txt); `pip check` returned `No broken requirements found.` and full transitive `pip-audit` returned `No known vulnerabilities found`.
- **Automated Quality & Security Suite (run inside `preflight_venv`)**:
  - `python scripts/check_contrast.py`: **57 / 57 PASSED**.
  - `python -m ruff check .`: **All checks passed**.
  - `python -m mypy repositories services utils routes`: **Success: no issues found in 35 source files**.
  - `python -m pytest -v --cov=. --cov-report=term-missing`: **34 / 34 PASSED** (`90%` coverage; `test_timezone_asia_kolkata_reporting_boundaries_while_storing_utc` & `test_production_preflight_boot_migrations_cookies_proxy_and_logging` verified).
- **Production Boot, Proxy, Cookies, Logging & Health Check**:
  - Verified missing/placeholder secrets abort `create_app('prod')` with `RuntimeError`.
  - Verified valid `ProductionConfig` executes Alembic migrations cleanly, sets `DEBUG=False`, `SESSION_COOKIE_SECURE=True`, `REMEMBER_COOKIE_SECURE=True`, `TRUSTED_PROXY_COUNT=1` (matching Render's single reverse-proxy hop via WSGI `ProxyFix`), falls back to in-memory cache when Redis is unreachable, outputs structured JSON logs (`JsonLogFormatter`), exposes callable WSGI entrypoint `app`, and serves `GET /health` -> HTTP `200` `{"status": "ok"}`.
- **Git Hygiene**: Zero `.env`, database (`*.db`), cookie, or uploaded user files tracked (`git ls-files`). `.agents/` is excluded in `.gitignore` and `.dockerignore`.
- **Not Executed Locally**: `docker build` / `docker compose up` and live POSIX `gunicorn` worker fork (`fcntl` requires Linux) did not run on this Windows host because neither Docker Engine nor WSL is installed; CI (`ubuntu-latest`) builds the Docker image on push/PR.

---

## 3. Target Branch, Render Configuration & Deployment Plan

- **Remote & Branches**:
  - Origin: `https://github.com/jagadeeshveeranki36/Expense-Tracker`
  - Existing live Render app (`https://expense-tracker-41m5.onrender.com/`) currently tracks `origin/ui-refresh` / `origin/main` (at `0babc1b`) paired with Render PostgreSQL (`expense_tracker_r6g1`).
  - Current verified code lives on `audit/production-readiness` (ahead of `redesign/unslop` `e50007f`).
- **Ordered Merge & Deploy Plan** *(awaiting user approval)*:
  1. Merge `audit/production-readiness` -> `redesign/unslop` -> `ui-refresh` and `main` (fast-forward where clean).
  2. Push updated branches to `origin` and confirm GitHub Actions CI passes (`contrast`, `ruff`, `mypy`, `pip-audit`, `pytest >= 80%`, and `docker build`).
  3. Confirm Render environment variables: `FLASK_ENV=prod`, `FLASK_DEBUG=false`, `DATABASE_URL` (PostgreSQL), `REDIS_URL` (recommended for multi-worker cache/rate-limit sync), strong `>= 32`-char `SECRET_KEY` / `WTF_CSRF_SECRET_KEY` / `JWT_SECRET_KEY`, `TRUSTED_PROXY_COUNT=1`, `DEFAULT_TIMEZONE=Asia/Kolkata` (or server default with `et_tz` browser override).
  4. Deploy on Render using `gunicorn --bind 0.0.0.0:$PORT --workers 2 --preload app:app` (`alembic_upgrade` runs automatically under `pg_advisory_lock(7249103)`), then smoke-test `GET /health`, login, dashboard currency/timezone rendering, and exports.

---

## 4. Rollback Procedure

- **Pre-deploy / GitHub branch rollback**: Revert merged commits or reset target branch cleanly back to `0babc1b` (prior Render release) or `e50007f` (`redesign/unslop`).
- **Render Dashboard rollback**: Select the previous green deployment in Render -> **Rollback to this deploy**.
- **Database safety**: Zero schema-altering migrations were introduced on `redesign/unslop` or `audit/production-readiness`; `0001_initial_currency` and `0002_phase2_features` remain intact and backward-compatible.
