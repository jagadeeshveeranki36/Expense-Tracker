# Security Posture & Audit Report (`SECURITY.md`)

This document details the security controls, identified vulnerabilities, implemented remediations, and dependency verification for Expense Tracker on branch `audit/production-readiness`.

---

## 1. Security Hardening Summary (Identified & Resolved)

| Severity | Finding | Remediation Implemented |
| --- | --- | --- |
| **High** | `get_client_ip()` trusted raw `X-Forwarded-For` headers directly (`split(',')[0]`), enabling trivial IP+email login-lockout bypass via header spoofing. | Removed direct `X-Forwarded-For` header parsing in `utils/security.py`; client IP now comes exclusively from `request.remote_addr` normalized by configurable `ProxyFix` (`TRUSTED_PROXY_COUNT`, default `0` in dev/test, `1` in prod). |
| **High** | Wildcard CORS (`origins: "*"`) configured globally across `/api/*` (`app.py`). | Replaced wildcard CORS with explicit `CORS_ORIGINS` allowlist (`[]` by default — disables cross-origin ACAO headers unless explicitly configured). |
| **Medium** | `api_v1_bp` was globally CSRF-exempt even when falling back to cookie sessions without an `Authorization: Bearer` header. | Added `_protect_cookie_v1_mutations` `@api_v1_bp.before_request` hook validating `X-CSRFToken` via `validate_csrf()` for cookie-authenticated `POST`/`PUT`/`PATCH`/`DELETE` requests while preserving stateless Bearer JWT and public auth endpoints. |
| **Medium** | Non-dict JSON payloads (`[]`, primitives, malformed JSON) caused `TypeError` (HTTP `500`) in `Schema(**raw)`. | Added `extract_json_dict()` + `_parse_body()` in `utils/schemas.py` / `routes/api_routes.py` / `routes/api_v1_routes.py` returning HTTP `400 ValidationError`. |
| **Medium** | Financial schemas accepted `NaN`, `Infinity`, and extreme float overflows. | Configured `allow_inf_nan=False` and `MAX_FINANCIAL_AMOUNT = 1_000_000_000.0` (`_check_finite_amount` validator) across all Pydantic schemas and WTForms `ExpenseForm`. |
| **Medium** | `username` and external URLs were interpolated unescaped into HTML transactional emails. | Added `html.escape()` around usernames and URLs in `services/mail_service.py`. |
| **Medium** | `ProductionConfig` defaulted `SESSION_COOKIE_SECURE` and `REMEMBER_COOKIE_SECURE` to `false`. | Changed `ProductionConfig` defaults for both flags to `true` (`config.py`, `.env.example`). |
| **Medium** | Client-side password symbol check (`/[^A-Za-z0-9]/`) mismatched server regex (`[!@#$%^&*(),.?":{}|<>_]`). | Standardized both JS (`static/js/main.js`) and Python (`utils/security.py`, `forms/register_form.py`) to accept printable non-alphanumeric characters (`[^A-Za-z0-9\s]`). |
| **Low** | `_is_safe_redirect` allowed protocol-relative edge patterns; non-integer `_user_id` crashed `load_user`; `@app.errorhandler(429)` rendered `errors/404.html`. | Hardened `_is_safe_redirect` (`//`, `\`, `\r`, `\n` rejected), wrapped `int(user_id)` cleanly in `load_user`, added `400`/`403` JSON & web error handlers, and added dedicated `templates/errors/429.html`. |
| **Low** | `sanitize_spreadsheet_cell` only checked unstripped index `0`. | Hardened to inspect `value.lstrip(' \t\r\n')` in `utils/finance.py` so padded formulas (`" =SUM(...)"`) are neutralized. |

---

## 2. Core Controls Inventory

- **Authentication & Passwords**: Bcrypt cost `12` (`BCRYPT_LOG_ROUNDS = 12` in dev/prod; `4` only in isolated unit tests), minimum 10 characters, common password blocklist, and `>= 1` lower, upper, digit, and printable symbol.
- **Throttling & Lockouts**: Flask-Limiter route limits plus persistent server-side `LoginAttempt` exponential backoff lockouts (`30s` doubling up to `30m` starting at 5 failures).
- **JWT & Session Isolation**: Signed `HS256` access (`15m`) + refresh (`7d`) tokens with JTI revocation (`RevokedToken`). Every expense, income, budget, category, tag, recurring rule, savings goal, and attachment query filters strictly by `user_id == current_user.id`.
- **File Uploads**:
  - Avatars capped at 2 MB, SVG uploads blocked (`400`), validated via Pillow `Image.verify()`, EXIF transposed & stripped, resized (`<= 512×512`), re-encoded to PNG under UUID filenames.
  - Receipts capped at 5 MB (`PNG`/`JPG`/`WEBP` re-encoded; `PDF` header `%PDF-` verified).
- **Headers & CSP**: Nonce-based `script-src 'self' 'nonce-<random>'`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`. All fonts and JS/CSS assets self-hosted under `static/vendor/`.
- **Production Startup Guard**: `ProductionConfig.validate()` aborts startup if `SECRET_KEY`, `WTF_CSRF_SECRET_KEY`, or `JWT_SECRET_KEY` is missing, placeholder, or under `16` chars (`>= 32` bytes recommended).

---

## 3. Dependency Vulnerability Scan (`pip-audit`)

- **Initial Scan (Baseline `redesign/unslop`)**: Found **75 known vulnerabilities across 6 packages**:
  - `Flask` `3.0.2` -> upgraded to **`3.1.3`**
  - `Flask-Cors` `4.0.0` -> upgraded to **`6.0.5`**
  - `PyJWT` `2.13.0` -> upgraded to **`2.15.1`**
  - `Pillow` `12.3.0` -> upgraded to **`13.0.0`**
  - `fpdf2` `2.7.8` -> upgraded to **`2.9.0`**
  - `gunicorn` `21.2.0` -> upgraded to **`27.0.1`**
- **Post-Remediation Verification**:
  - `python -m pip_audit -r requirements.txt --no-deps --disable-pip` returned **`No known vulnerabilities found`** (`exit 0`), and `python -m pip check` confirmed `No broken requirements found.`.
  - Patched transitive runtime dependencies (`Werkzeug==3.1.9`, `urllib3==2.8.1`, `certifi==2026.11.20`, `idna==3.22`, `dnspython==2.9.2`) in both the environment and `requirements.txt` (eliminating all transitive advisories belonging to Expense Tracker dependencies; remaining advisories in a full global `python -m pip_audit` scan belong solely to unrelated pre-installed OS/user packages such as `nltk`, `spsdk`, `PyGithub`, `gitpython`, `pylint`, `pip`, `setuptools`).
