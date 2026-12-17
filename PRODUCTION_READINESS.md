# Production Readiness Dossier (`PRODUCTION_READINESS.md`)

**Branch:** `audit/production-readiness` (branched from `redesign/unslop` `e50007f`)  
**Status:** **READY FOR PRODUCTION** (pending explicit deployment/merge approval; zero unresolved critical or high issues)

---

## 1. Phase-by-Phase Commits & Fixes Applied

1. **Phase 1 — Security Hardening (`86a8263`)**
   - Configured environment-driven `TRUSTED_PROXY_COUNT` on `ProxyFix`, removed raw `X-Forwarded-For` spoofing in `get_client_ip()`.
   - Disabled wildcard CORS by default (`CORS_ORIGINS` env list).
   - Enforced CSRF token validation for cookie-authenticated `/api/v1/*` unsafe requests (`_protect_cookie_v1_mutations`), preserving Bearer JWT clients.
   - Added `extract_json_dict()` + finite amount guards (`allow_inf_nan=False`, `MAX_FINANCIAL_AMOUNT = 1_000_000_000.0`).
   - Escaped HTML email user fields, defaulted production cookies (`SESSION_COOKIE_SECURE` / `REMEMBER_COOKIE_SECURE`) to `true`, aligned password symbol checks across JS & Python, added `templates/errors/429.html` + `400`/`403` error handlers, padded formula sanitization, and upgraded 6 vulnerable packages (`pip-audit`: 75 CVEs -> **0**).
2. **Phase 2 — Human-Written Code Quality (`e89c57c`)**
   - Deleted obsolete React/Vite SPA scaffolding (`utils/spa.py`, `/assets/<path>` handler, phantom SPA catch-alls in `routes/dashboard_routes.py`, and dead `check_budget_warning` / `CURRENCY_RATES`). Replaced `/login`, `/register`, `/forgot-password`, `/profile` shortcuts with clean redirects.
   - Deduplicated route/API validation (`_parse_body`, `_link_session_account`, `_pagination_args`, `_flash_budget_overrun`) and moved inline `#budget-api-form` JS from `templates/reports.html` into `static/js/charts.js`.
   - Repaired `.github/workflows/ci.yml` (removed broken `cd frontend && npm ci`, added contrast check, `ruff`, `mypy`, `pip-audit`, coverage pytest, and Docker build).
3. **Phase 3 — Financial Accuracy & Performance (`ae1fe1f`)**
   - Added `Decimal` `ROUND_HALF_UP` `round_money()` precision across dashboard, budgets, expenses, incomes, recurring transactions, and goals.
   - Fixed budget utilization & remaining-budget calculations to measure strictly against budgeted categories instead of mixing unbudgeted category spend.
   - Standardized UTC timestamps across services/forms and restricted budget overrun alert emails to active-month crossings deduplicated via `budget_alert_key` (cleared when budgets change).
   - Cut SQL queries in `ExpenseRepository` / `list_expenses` (`_SlicePagination`, 2 queries -> 1), `DashboardService.get_dashboard_summary` (1 indexed user scan instead of repeated range queries), and `DashboardService.get_reports_summary` (from 14 queries down to 2 range queries).
   - Added 30s Redis retry backoff (`CacheStore._redis_retry_after`) for graceful fallback when Redis is unreachable.
   - Aligned PDF/Excel exports to the Unslop ocean-teal `#0B6E6E` palette and removed decorative emojis from `<select>` labels.
4. **Phase 4 — Comprehensive Testing, Lighthouse & Verification (this commit)**
   - Expanded `tests/test_security_and_financial_edge_cases.py` covering every security fix, financial precision edge case, Redis fallback, FX HTTP caching, error handlers, and web CRUD flows.
   - Verified before-vs-after coverage improvement: **`22` tests / `83%` -> `32` tests / `90%`** total coverage (`0` failures, `0` skipped).

---

## 2. Modified & Deleted Files vs `redesign/unslop`

- **Added**: `templates/errors/429.html`, `tests/test_security_and_financial_edge_cases.py`, `SECURITY.md`, `PRODUCTION_READINESS.md`
- **Deleted**: `utils/spa.py`
- **Modified Config/CI/Docs**: `.env.example`, `.github/workflows/ci.yml`, `config.py`, `requirements.txt`, `README.md`, `DESIGN.md`, `QA.md`
- **Modified App/Routes/Services/Utils/Forms/Models**: `app.py`, `forms/expense_form.py`, `forms/register_form.py`, `models/expense.py`, `routes/api_routes.py`, `routes/api_v1_routes.py`, `routes/auth_routes.py`, `routes/dashboard_routes.py`, `routes/expense_routes.py`, `routes/report_routes.py`, `services/budget_service.py`, `services/dashboard_service.py`, `services/expense_service.py`, `services/goal_service.py`, `services/income_service.py`, `services/mail_service.py`, `services/recurring_service.py`, `utils/__init__.py`, `utils/cache.py`, `utils/finance.py`, `utils/schemas.py`, `utils/security.py`
- **Modified Frontend/Tests**: `static/js/charts.js`, `static/js/main.js`, `templates/reports.html`, `tests/test_auth.py`

---

## 3. Deployment Requirements

1. Run behind Gunicorn + reverse proxy: `gunicorn --bind 0.0.0.0:$PORT --workers 2 --preload app:app` (`FLASK_DEBUG=false`, `FLASK_ENV=prod`).
2. Supply unique random `SECRET_KEY`, `WTF_CSRF_SECRET_KEY`, and `JWT_SECRET_KEY` (`>= 32` chars each), plus managed PostgreSQL `DATABASE_URL`.
3. Provision `REDIS_URL` in multi-worker production so Flask-Limiter counters, dashboard cache, and budget overrun alert deduplication remain synchronized across workers.
4. Configure SMTP (`MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`) if verification/reset/budget emails should be delivered externally.
5. Verify `TRUSTED_PROXY_COUNT` matches your ingress architecture (`1` on Render/single Nginx).

---

## 4. Remaining Known Limitations

- Single-node in-memory fallback (`CacheStore`, `memory://` limiter) does not share state across separate Gunicorn worker processes if `REDIS_URL` is omitted.
- Local SQLite (`database/expense.db`) is intended only for local development/testing; production relies on PostgreSQL + `pg_advisory_lock` Alembic startup coordination.
- Upstream dependency `openpyxl==3.1.2` internally calls `datetime.utcnow()` when writing workbook metadata (emits Python 3.14 `DeprecationWarning` inside `openpyxl` library code during XLSX export tests; harmless to functionality).
- Mobile Lighthouse scores on authenticated views (`94–95` accessibility, `96–98` performance) pass the `>= 90` target cleanly; remaining minor audit items relate to compact mobile icon-button spacing.

---

## 5. Rollback Instructions

If an issue is discovered after merging or deploying `audit/production-readiness`:
- **Branch rollback (pre-merge / local)**:
  ```bash
  git checkout redesign/unslop
  ```
- **Revert specific hardening commits cleanly without altering schema** (no Alembic schema migrations were changed in `audit/production-readiness`):
  ```bash
  git revert --no-commit <commit_hash>..HEAD
  git commit -m "revert: roll back audit/production-readiness hardening changes"
  ```
- **Database safety**: Zero destructive migrations were introduced; `0001_initial_currency` and `0002_phase2_features` remain unchanged and backward-compatible.
