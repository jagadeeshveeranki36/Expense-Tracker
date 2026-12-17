# Production Readiness & Operational Handover (`PRODUCTION_READINESS.md`)

**Verified Production Application Commit:** `90ff42f5bf0446dd5a11e33d61141f9f92857f22` (`90ff42f`)  
**Pull Request:** [PR #1 — `audit/production-readiness` -> `ui-refresh`](https://github.com/jagadeeshveeranki36/Expense-Tracker/pull/1) (**Merged**)  
**CI Run:** [GitHub Actions CI Run `50102769409`](https://github.com/jagadeeshveeranki36/Expense-Tracker/actions/runs/50102769409) (**Success** — includes Docker build & Gunicorn `/health` container test)  
**Live Application URL:** [https://expense-tracker-41m5.onrender.com/](https://expense-tracker-41m5.onrender.com/)  
**Render Service / Latest Config Deploy:** `srv-dcd3r6k0916s73b9aevg` / `dep-dci13k29lscs73b13m30` (**Live** — `Auto-Deploy: On Commit` on `ui-refresh`)  
**Status:** **OPERATIONAL HANDOVER COMPLETE**

---

## 1. Phase & Remediation Summary (Up to Release Commit `90ff42f`)

1. **Security Hardening (`86a8263`, `a06a057`)**
   - Configured environment-driven `TRUSTED_PROXY_COUNT` on `ProxyFix` (`1` in `ProductionConfig`, matching Render's single reverse-proxy hop) and removed raw `X-Forwarded-For` spoofing in `get_client_ip()`.
   - Replaced wildcard CORS with explicit `CORS_ORIGINS` allowlisting (`[]` disabled by default).
   - Enforced CSRF token validation on cookie-authenticated `/api/v1/*` unsafe mutations while preserving Bearer JWT clients.
   - Enforced dict-only JSON request parsing (`extract_json_dict()`), rejected `NaN`/`Infinity`, capped financial amounts (`1_000_000_000.0`), escaped HTML email fields, defaulted `SESSION_COOKIE_SECURE` and `REMEMBER_COOKIE_SECURE` to `true`, aligned password symbol checks across JS & Python, padded spreadsheet formula sanitization, added dedicated `429.html` + `400`/`403` error handlers, upgraded 6 vulnerable direct packages (`75` CVEs -> `0`), and pinned patched transitive packages (`Werkzeug==3.1.9`, `urllib3==2.8.1`, `certifi==2026.11.20`, `idna==3.22`, `dnspython==2.9.2`, `tzdata==2026.6`).
2. **Code Quality & CI/Docker (`e89c57c`, `a242de6`, `246de5d`)**
   - Removed obsolete React/Vite SPA scaffolding (`utils/spa.py`, `/assets/<path>`), deduplicated route/service helpers, moved `#budget-api-form` JS into `static/js/charts.js`, added `pythonpath = ["."]` to `pyproject.toml`, excluded `.agents/` via `.gitignore` and `.dockerignore`, and added CI Docker container startup + `GET /health` smoke testing.
3. **Financial Precision, Timezone Boundaries & Multi-Worker Cache (`ae1fe1f`, `763dd6b`, `90ff42f`)**
   - Applied `Decimal` `ROUND_HALF_UP` rounding (`round_money()`), isolated budget utilization/remaining calculations strictly to budgeted categories, cut dashboard/report query counts, deduplicated current-month overrun emails (`budget_alert_key`), and aligned exports to `#0B6E6E`.
   - Added local timezone calendar boundaries (`DEFAULT_TIMEZONE=Asia/Kolkata`, `X-Timezone`, browser `et_tz` sync in `static/js/theme.js`) while preserving UTC storage on all DB `DateTime` columns.
   - Updated `CacheStore` to bypass unshared worker-local RAM under multi-worker Gunicorn when `REDIS_URL` is absent, resolving cross-worker stale dashboard/report views observed on Render (`--workers 2`).

---

## 2. Verified Checks & Production Configuration

- **Local & Isolated Venv Suite**:
  - `python scripts/check_contrast.py`: **57 / 57 PASS**
  - `python -m ruff check .`: **PASS**
  - `python -m mypy repositories services utils routes`: **PASS** (`35` source files, `0` issues)
  - `python -m pip check` & `pip-audit` (isolated `requirements.txt` env + CI): **PASS** (`0` known CVEs)
  - `pytest -v --cov=. --cov-report=term-missing --cov-fail-under=80`: **34 / 34 PASS** (**90.17%** coverage, `0` skipped)
- **GitHub Actions CI (`50102769409` on `90ff42f`)**: **PASS** (`quality-security-and-tests` + `docker-build` container Gunicorn `/health` smoke test).
- **Render Production Configuration & Live Verification**:
  - **Health Check Path**: `/health` (`GET https://expense-tracker-41m5.onrender.com/health` -> HTTP `200`, `{"status":"ok"}`).
  - **Start Command**: `gunicorn --bind 0.0.0.0:$PORT --workers 2 --preload app:app`.
  - **Configured Env Keys (10)**: `CAPTCHA_PROVIDER`, `DATABASE_URL`, `DEFAULT_TIMEZONE` (`Asia/Kolkata`), `EXCHANGE_RATE_API_URL`, `FLASK_DEBUG`, `FLASK_ENV`, `JWT_SECRET_KEY`, `PYTHON_VERSION`, `SECRET_KEY`, `WTF_CSRF_SECRET_KEY`.
  - **Live E2E Verification**: Passed landing, Light/Dark modes, `1440×900` & `390×844` responsive overflow checks (`0` overflow), disposable registration/login, Quick-Add, budgets (`33.3%`), edit & overrun (`116.7%` / `$50.00` excess across `4/4` reloads per view), charts, delete modal, currency conversion (`USD -> INR`), multi-wallet isolation, account deletion cleanup, `0` console/network errors, and clean Gunicorn + Alembic `PostgresqlImpl` logs (`0` HTTP `500` errors).

---

## 3. External PostgreSQL Backup & Redis Recommendations

- **External PostgreSQL Backup & Recovery Status**:
  - Inspection of `Jagadeesh's workspace` (`HOBBY`, single service `Expense-Tracker`) confirms **no Render-managed PostgreSQL instance exists inside this Render workspace**. `DATABASE_URL` points to an external PostgreSQL host (configured outside this workspace), so Render-managed database backups / PITR snapshots are **not visible or managed here**.
  - **Recommended Backup & Recovery Procedure (non-destructive)**:
    1. Verify automated backups / point-in-time recovery directly on the external PostgreSQL provider dashboard.
    2. Schedule automated off-site logical backups using `pg_dump`:
       ```bash
       pg_dump "$DATABASE_URL" --format=custom --no-owner --no-privileges -f "backup_$(date -u +%Y%m%dT%H%M%SZ).dump"
       ```
    3. Test restores periodically against an isolated staging database (`pg_restore --clean --if-exists --no-owner -d "$STAGING_DATABASE_URL" backup.dump`) before running schema migrations.
- **Compatible Redis Recommendation (Not Provisioned)**:
  - **Option A — Render Key Value (same `Virginia (US East)` region)**:
    - *Free tier (`$0/mo`, `25 MB` RAM, `50` connections, no persistence)*: suitable only for ephemeral cache & rate-limit sharing (cleared on restart).
    - *Starter tier (`$10/mo`, `256 MB` RAM, `250` connections, `Journal + Snapshot` persistence)*: recommended when durable cross-worker `budget_alert_key` deduplication and persistent `Flask-Limiter` lockouts are required.
  - **Option B — External TLS Redis** (e.g., Upstash Redis free tier using `rediss://...` with `redis==8.2.0`): compatible with both `CacheStore` and `Flask-Limiter` without provisioning paid Render add-ons; configure via `REDIS_URL` in Render Environment.

---

## 4. Remaining Operational Limitations

- **`REDIS_URL` unset**: Multi-worker `CacheStore` bypasses per-worker RAM cleanly so financial figures remain live and consistent across workers, while `Flask-Limiter` rate-limit buckets and `budget_alert_key` email deduplication markers stay worker-local until `REDIS_URL` is configured.
- **External Postgres backups**: Not managed inside `Jagadeesh's workspace` on Render; rely on external provider snapshots or scheduled `pg_dump` jobs.
- **Render Free Plan constraints**: Idle instances spin down cleanly (~50s cold wake), and Render `Request logs` are disabled on the Free plan (`Application logs` remain active).
- **Upstream `openpyxl==3.1.2`**: Internally calls `datetime.utcnow()` when writing XLSX workbook timestamps under Python 3.14 (harmless library warning; app code stores UTC cleanly).

---

## 5. Non-Destructive Rollback Procedure

Prefer `git revert` (preserves linear audit history without rewriting or force-pushing shared branches):

```bash
# 1. Inspect commit history on ui-refresh and identify the commit(s) to undo
git checkout ui-refresh
git pull origin ui-refresh
git log --oneline -n 10

# 2. Revert non-destructively (example: revert back to prior Render release 0babc1b)
# For a range ending at HEAD, pass oldest_unwanted^..HEAD or revert commits newest-first:
git revert --no-commit 0babc1b..90ff42f
git commit -m "revert: roll back deployment changes toward 0babc1b"

# 3. Push cleanly (fast-forward) so CI runs and Render auto-deploys the reverted state
git push origin ui-refresh
```

- **Render Instant Rollback**: Alternatively, open Render Dashboard -> `Expense-Tracker` (`srv-dcd3r6k0916s73b9aevg`) -> **Deploys**, select deploy `dep-dcdo6i6q1p3s738gg01g` (`0babc1b`), and click **Rollback to this deploy**.
- **Database safety**: Zero schema-altering migrations were introduced on `redesign/unslop` or `audit/production-readiness` (`0001_initial_currency` and `0002_phase2_features` remain unchanged and backward-compatible).
