# Expense Tracker — Multi-Currency Personal Finance

**Live App:** [https://expense-tracker-41m5.onrender.com/](https://expense-tracker-41m5.onrender.com/)

A multi-currency personal finance ledger built with Flask, SQLAlchemy, Alembic migrations, and an accessible Light/Dark Bootstrap + Chart.js interface refined under the Unslop design system.

---

## Core Features

- **Multi-Currency Canonical Ledger**: Stores original amount, original currency, canonical base USD amount (`Decimal` `ROUND_HALF_UP` rounding), and entry FX rate; dynamically converts historical expenses, budgets, and reports using cached daily rates from `frankfurter.app` with an offline fallback table.
- **Multi-Account Switcher (Up to 5 Accounts)**: Link and switch between up to 5 separate bank/ledger wallets in one session without mixing user data.
- **Budgets & Overspend Alerts**: Monthly category caps isolated strictly to budgeted categories, progress bars, dashboard alert banners, and deduplicated current-month overrun emails.
- **Analytics & Exports**: Theme-aware Chart.js visuals (daily spending velocity line chart, zero-gap category share ring, rolling 6-month expenses vs. income bars), CSV import with row-level error reporting, formula-injection-safe CSV/Excel/PDF exports (`#0B6E6E` Unslop palette), and GDPR JSON export.
- **Versioned REST API (`/api/v1`)**: Bearer JWT access + refresh rotation with revocation, cookie-session CSRF protection on unsafe mutations, strict Pydantic schema validation, and Swagger UI at `/api/docs/`.

---

## Architecture

- **Web & API**: `app.py` (App Factory, configurable `ProxyFix`, strict nonce CSP, gzip compression, Gunicorn), `routes/`, `forms/`
- **Business & Data Layers**: `services/` -> `repositories/` -> `models/` (`PostgreSQL` in Docker/prod, `SQLite` in dev/test, Alembic migrations in `migrations/`)
- **UI & Assets**: `templates/`, `static/css/`, `static/js/`, `static/fonts/`, `static/images/`, plus `worker.py` for APScheduler recurring jobs

---

## Quick Start (Local Development)

```bash
python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1
# macOS/Linux: source venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
python app.py
```

Open `http://127.0.0.1:5000/` (`HOST=127.0.0.1`, `FLASK_DEBUG=false` by default).

## Production / Render Deployment

```bash
gunicorn --bind 0.0.0.0:$PORT --workers 2 --preload app:app
```

Required production environment variables:
- `FLASK_ENV=prod`
- `DATABASE_URL` (`postgresql://...` or `postgresql+psycopg2://...`)
- `SECRET_KEY`, `WTF_CSRF_SECRET_KEY`, `JWT_SECRET_KEY` (each `>= 16` chars, `>= 32` bytes recommended for HS256 JWT; startup aborts if missing/placeholder)
- `REDIS_URL` (recommended in multi-worker production so rate limits, cache, and alert markers share state)
- `TRUSTED_PROXY_COUNT=1` (matches Render / single Nginx reverse proxy; set `0` if exposed directly without a proxy)
- `DEFAULT_TIMEZONE=Asia/Kolkata` (configured on Render for calendar daily/monthly/yearly reporting boundaries; browser clients also sync local IANA zone via `et_tz`)
- `SESSION_COOKIE_SECURE=true`, `REMEMBER_COOKIE_SECURE=true` (default `true` in `ProductionConfig`)
- `CORS_ORIGINS` (optional comma-separated allowlist; empty disables cross-origin CORS by default)

## Operational Verification & Handover

- **Production Commit**: `90ff42f5bf0446dd5a11e33d61141f9f92857f22` (`90ff42f`) via [PR #1](https://github.com/jagadeeshveeranki36/Expense-Tracker/pull/1)
- **CI Run**: [GitHub Actions `50102769409`](https://github.com/jagadeeshveeranki36/Expense-Tracker/actions/runs/50102769409) (`contrast`, `ruff`, `mypy`, `pip-audit`, `pytest >= 80%`, `docker build` + Gunicorn `/health`)
- **Health Endpoint**: `https://expense-tracker-41m5.onrender.com/health` (`GET` -> HTTP `200`, `{"status":"ok"}`; configured in Render Health Check Path)

## Verification & Audit Documentation

- [DESIGN.md](DESIGN.md) — Unslop color palette, typography, and verified 57/57 WCAG AA contrast matrix
- [QA.md](QA.md) — Automated test coverage, Lighthouse desktop/mobile scores, and browser E2E matrix
- [SECURITY.md](SECURITY.md) — Security hardening controls, threat protections, and `pip-audit` results
- [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md) — Complete engineering audit, performance wins, limitations, and rollback steps
