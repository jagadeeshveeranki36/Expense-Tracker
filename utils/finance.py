"""Shared currency conversion, live exchange rate caching, category metadata, and export/security helpers."""

import json
import math
import os
import time
from datetime import date, datetime, timezone, tzinfo
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from urllib.parse import unquote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests
from flask import current_app, has_app_context, has_request_context, request


def utc_now() -> datetime:
    """Returns timezone-aware current UTC datetime."""
    return datetime.now(timezone.utc)


def _parse_zoneinfo(candidate: str | None) -> tzinfo | None:
    """Safely parses an IANA timezone name into a ZoneInfo instance."""
    if not candidate:
        return None
    cleaned = unquote(str(candidate)).strip()
    if not cleaned or len(cleaned) > 64:
        return None
    if cleaned.upper() == 'UTC':
        return timezone.utc
    if '/' not in cleaned:
        return None
    try:
        return ZoneInfo(cleaned)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def get_user_timezone(user=None) -> tzinfo:
    """Resolves reporting timezone from X-Timezone header, et_tz cookie, user setting, or DEFAULT_TIMEZONE."""
    if has_request_context():
        header_tz = _parse_zoneinfo(request.headers.get('X-Timezone'))
        if header_tz is not None:
            return header_tz
        cookie_tz = _parse_zoneinfo(request.cookies.get('et_tz'))
        if cookie_tz is not None:
            return cookie_tz

    user_tz = _parse_zoneinfo(getattr(user, 'timezone', None)) if user is not None else None
    if user_tz is not None:
        return user_tz

    default_name = (
        current_app.config.get('DEFAULT_TIMEZONE', 'UTC')
        if has_app_context()
        else os.environ.get('DEFAULT_TIMEZONE', 'UTC')
    )
    return _parse_zoneinfo(default_name) or timezone.utc


def local_now(user=None) -> datetime:
    """Returns current datetime converted to the user's local reporting timezone."""
    return utc_now().astimezone(get_user_timezone(user))


def local_today(user=None) -> date:
    """Returns today's calendar date in the user's local reporting timezone."""
    return local_now(user).date()


def round_money(value, places=2):
    """Rounds a numeric monetary amount using Decimal ROUND_HALF_UP precision."""
    try:
        num = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(num):
        return 0.0
    quant = Decimal('1') if places <= 0 else Decimal('1.' + ('0' * places))
    try:
        return float(Decimal(str(num)).quantize(quant, rounding=ROUND_HALF_UP))
    except InvalidOperation:
        return 0.0

FALLBACK_RATES = {
    'USD': 1.0,
    'EUR': 0.92,
    'GBP': 0.79,
    'INR': 83.3,
    'JPY': 156.0,
    'AUD': 1.50,
    'CAD': 1.36,
    'CNY': 7.24,
}

CURRENCY_SYMBOLS = {
    'USD': '$',
    'EUR': '€',
    'GBP': '£',
    'INR': '₹',
    'JPY': '¥',
    'AUD': 'A$',
    'CAD': 'C$',
    'CNY': '¥',
}

CURRENCY_CHOICES = [
    ('USD', 'USD ($)'),
    ('EUR', 'EUR (€)'),
    ('GBP', 'GBP (£)'),
    ('INR', 'INR (₹)'),
    ('JPY', 'JPY (¥)'),
    ('AUD', 'AUD (A$)'),
    ('CAD', 'CAD (C$)'),
    ('CNY', 'CNY (¥)'),
]

CATEGORIES = [
    {'name': 'Food', 'icon': 'bi-cup-hot', 'label': 'Food', 'color': '#0B6E6E'},
    {'name': 'Travel', 'icon': 'bi-airplane', 'label': 'Travel', 'color': '#1D4F91'},
    {'name': 'Shopping', 'icon': 'bi-bag', 'label': 'Shopping', 'color': '#7A3E7A'},
    {'name': 'Bills', 'icon': 'bi-receipt', 'label': 'Bills', 'color': '#8A5A00'},
    {'name': 'Entertainment', 'icon': 'bi-film', 'label': 'Entertainment', 'color': '#4B5B6B'},
    {'name': 'Healthcare', 'icon': 'bi-heart-pulse', 'label': 'Healthcare', 'color': '#B42318'},
    {'name': 'Education', 'icon': 'bi-book', 'label': 'Education', 'color': '#14663B'},
    {'name': 'Others', 'icon': 'bi-tag', 'label': 'Others', 'color': '#4B5B6B'},
]

CATEGORY_MAP = {cat['name']: cat for cat in CATEGORIES}
VALID_CATEGORIES = {cat['name'] for cat in CATEGORIES}
CATEGORY_CHOICES = [(cat['name'], cat['label']) for cat in CATEGORIES]

COMMON_PASSWORDS = {
    '1234567890', 'password123', 'password123!', 'qwerty1234', 'qwerty123!',
    'admin12345', 'welcome123!', 'letmein123!', 'iloveyou123', 'abc1234567',
    'passw0rd123', '123456789a', 'changeme123', 'test123456', 'expense123',
}

_RATE_CACHE = {
    'rates': dict(FALLBACK_RATES),
    'fetched_at_epoch': 0.0,
    'updated_at': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
    'source': 'fallback',
}


def get_exchange_rates_snapshot(force_refresh=False):
    """Returns dict with {'rates', 'updated_at', 'source'} cached for 24h via frankfurter.app with fallback."""
    now_epoch = time.time()
    ttl = 86400
    cache_file = None
    api_url = 'https://api.frankfurter.app/latest?from=USD'
    is_testing = False

    if has_app_context():
        ttl = int(current_app.config.get('EXCHANGE_RATE_TTL_SECONDS', 86400))
        cache_file = current_app.config.get('EXCHANGE_RATE_CACHE_FILE')
        api_url = current_app.config.get('EXCHANGE_RATE_API_URL', api_url)
        is_testing = bool(current_app.config.get('TESTING'))

    # Return in-memory cache if still fresh
    if not force_refresh and (now_epoch - _RATE_CACHE['fetched_at_epoch']) < ttl and _RATE_CACHE['fetched_at_epoch'] > 0:
        return dict(_RATE_CACHE)

    # Check disk cache if available
    if not force_refresh and cache_file and os.path.exists(cache_file):
        try:
            with open(cache_file, 'r', encoding='utf-8') as f:
                disk_data = json.load(f)
            if (now_epoch - float(disk_data.get('fetched_at_epoch', 0))) < ttl:
                rates = dict(FALLBACK_RATES)
                for k, v in (disk_data.get('rates') or {}).items():
                    if k in rates and float(v) > 0:
                        rates[k] = float(v)
                _RATE_CACHE.update({
                    'rates': rates,
                    'fetched_at_epoch': float(disk_data.get('fetched_at_epoch', now_epoch)),
                    'updated_at': disk_data.get('updated_at', _RATE_CACHE['updated_at']),
                    'source': disk_data.get('source', 'cached'),
                })
                return dict(_RATE_CACHE)
        except Exception:
            pass

    # In testing mode, skip outbound HTTP and return deterministic fallback
    if is_testing:
        _RATE_CACHE.update({
            'rates': dict(FALLBACK_RATES),
            'fetched_at_epoch': now_epoch,
            'updated_at': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
            'source': 'fallback',
        })
        return dict(_RATE_CACHE)

    # Fetch live rates from frankfurter.app
    try:
        resp = requests.get(api_url, timeout=4)
        resp.raise_for_status()
        payload = resp.json()
        api_rates = payload.get('rates') or {}
        merged = dict(FALLBACK_RATES)
        merged['USD'] = 1.0
        for code in FALLBACK_RATES:
            if code != 'USD' and code in api_rates and float(api_rates[code]) > 0:
                merged[code] = float(api_rates[code])

        updated_label = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
        _RATE_CACHE.update({
            'rates': merged,
            'fetched_at_epoch': now_epoch,
            'updated_at': updated_label,
            'source': 'live',
        })
        if cache_file:
            try:
                os.makedirs(os.path.dirname(cache_file), exist_ok=True)
                with open(cache_file, 'w', encoding='utf-8') as f:
                    json.dump(_RATE_CACHE, f)
            except Exception:
                pass
        return dict(_RATE_CACHE)
    except Exception:
        _RATE_CACHE.update({
            'rates': dict(FALLBACK_RATES),
            'fetched_at_epoch': now_epoch,
            'updated_at': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
            'source': 'fallback',
        })
        return dict(_RATE_CACHE)


def get_current_rates():
    """Returns active currency rate map relative to USD."""
    return get_exchange_rates_snapshot()['rates']


def convert_to_usd(amount, from_currency, rates=None):
    """Converts an amount from `from_currency` into canonical USD."""
    rate_map = rates or get_current_rates()
    rate = float(rate_map.get(from_currency, 1.0))
    return float(amount) / rate if rate > 0 else float(amount)


def convert_from_usd(usd_amount, to_currency, rates=None):
    """Converts canonical USD amount into `to_currency`."""
    rate_map = rates or get_current_rates()
    rate = float(rate_map.get(to_currency, 1.0))
    return float(usd_amount) * rate


def convert_currency(amount, from_currency, to_currency, rates=None):
    """Converts an amount from one supported currency to another."""
    if from_currency == to_currency:
        return float(amount)
    rate_map = rates or get_current_rates()
    return convert_from_usd(convert_to_usd(amount, from_currency, rate_map), to_currency, rate_map)


def get_conversions(amount, base_currency):
    """Converts an amount from a base currency into all 8 supported currencies."""
    rate_map = get_current_rates()
    return [
        {
            'code': code,
            'symbol': CURRENCY_SYMBOLS.get(code, '$'),
            'amount': convert_currency(amount, base_currency, code, rate_map),
        }
        for code in FALLBACK_RATES
    ]


def subtract_months(year, month, offset):
    """Returns (year, month) for `offset` calendar months before `(year, month)`."""
    total_months = (year * 12 + (month - 1)) - offset
    target_year = total_months // 12
    target_month = (total_months % 12) + 1
    return target_year, target_month


def month_date_bounds(year, month):
    """Returns inclusive start_date and exclusive end_date for DB-agnostic range queries."""
    start = date(year, month, 1)
    if month == 12:
        end = date(year + 1, 1, 1)
    else:
        end = date(year, month + 1, 1)
    return start, end


def sanitize_spreadsheet_cell(value):
    """Neutralizes CSV/Excel formula injection payloads starting with =, +, -, @, tab, CR, or LF."""
    if not isinstance(value, str):
        return value
    stripped = value.lstrip(' \t\r\n')
    if (value and value[0] in ('=', '+', '-', '@', '\t', '\r', '\n')) or (
        stripped and stripped[0] in ('=', '+', '-', '@')
    ):
        return "'" + value
    return value


def is_common_password(password):
    """Checks whether a password is on the weak/common password blocklist."""
    low = (password or '').strip().lower()
    if low in COMMON_PASSWORDS:
        return True
    for common in ('password', '12345678', 'qwerty', 'admin123'):
        if common in low and len(low) <= 12:
            return True
    return False
