# Expense Tracker — Multi-Currency Personal Finance

**Live App:** [https://expense-tracker-41m5.onrender.com/](https://expense-tracker-41m5.onrender.com/)

A multi-currency personal finance ledger built with Flask, SQLAlchemy, Alembic migrations, and an accessible Light/Dark Bootstrap + Chart.js UI.

---

## Core Features

- **Multi-Currency Canonical Ledger**: Stores original amount, original currency, base USD amount, and entry FX rate; dynamically converts historical expenses, budgets, and reports using cached daily rates from `frankfurter.app` with an offline fallback table.
- **Multi-Account Switcher (Up to 5 Accounts)**: Link and switch between up to 5 separate bank/ledger accounts in one session without mixing data.
- **Budgets & Overspend Alerts**: Monthly category caps with progress tracking, quick-edit controls, and overspend alert banners on the dashboard.
- **Analytics & Exports**: Theme-aware Chart.js visuals (category doughnut with accessible patterns, daily velocity line chart, 6-month expenses vs. income bar chart), CSV bulk import with row-level error reporting, formula-injection-safe CSV/Excel/PDF exports, and full GDPR JSON data export.
- **REST API v1 & OpenAPI Docs**: JWT + session-authenticated endpoints under `/api/v1` with Swagger UI at [`/api/docs/`](https://expense-tracker-41m5.onrender.com/api/docs/).
- **Calm Fintech UI & Accessibility**: Self-hosted `Sora`, `DM Sans`, and `JetBrains Mono` fonts, WCAG AA verified Light/Dark palette (`data-theme` + `data-bs-theme`), `prefers-reduced-motion` support, and responsive mobile bottom navigation.

---

## Architecture

- **Web & API**: `app.py` (App Factory, `ProxyFix`, strict nonce CSP, Gunicorn), `routes/`, `forms/`
- **Business & Data Layers**: `services/` &rarr; `repositories/` &rarr; `models/` (`PostgreSQL` in prod, `SQLite` in dev/test, managed by Alembic in `migrations/`)
- **UI & Assets**: `templates/`, `static/css/`, `static/js/`, `static/fonts/`, `static/images/`

---

## Quick Start (Local)

```bash
python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1
# macOS/Linux: source venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
python app.py
```

Open `http://127.0.0.1:5000/`.

## Production / Render Command

```bash
gunicorn --bind 0.0.0.0:$PORT --workers 2 --preload app:app
```

Required production environment variables: `FLASK_ENV=prod`, `DATABASE_URL` (`postgresql://...`), `SECRET_KEY`, `WTF_CSRF_SECRET_KEY`, `JWT_SECRET_KEY`, `SESSION_COOKIE_SECURE=true`, `REMEMBER_COOKIE_SECURE=true`.

## Verification Docs

- [DESIGN.md](DESIGN.md) — Color palette, typography, and verified 57/57 WCAG contrast table
- [AUDIT.md](AUDIT.md) — UI layer audit
- [QA.md](QA.md) — Automated tests, contrast checks, Lighthouse scores, and E2E browser verification
