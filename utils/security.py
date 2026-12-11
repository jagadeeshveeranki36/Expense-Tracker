"""Security utilities: structured JSON logging, Flask-Limiter, Turnstile/hCaptcha, Pillow avatar sanitization, password rules."""

import io
import json
import logging
import os
import re
import uuid
from datetime import datetime, timedelta, timezone

import requests
from flask import current_app, request, session
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from PIL import Image, ImageOps, UnidentifiedImageError

from models import db
from models.login_attempt import LoginAttempt
from utils.finance import is_common_password

limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[],
    storage_uri="memory://",
)


class JsonLogFormatter(logging.Formatter):
    """Structured JSON log formatter for application and security events."""
    def format(self, record):
        payload = {
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
        }
        if hasattr(record, 'extra_fields') and isinstance(record.extra_fields, dict):
            payload.update(record.extra_fields)
        if record.exc_info:
            payload['exception'] = self.formatException(record.exc_info)
        return json.dumps(payload)


def configure_structured_logging(app):
    """Attaches structured JSON logging handler to the Flask app."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    app.logger.handlers.clear()
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO if not app.debug else logging.DEBUG)


def validate_password_complexity(password):
    """Enforces 10+ chars, common-password check, and upper/lower/digit/symbol complexity."""
    if not password or len(password) < 10:
        return 'Password must be at least 10 characters long.'
    if is_common_password(password):
        return 'Password is too common. Please choose a stronger passphrase.'
    if not re.search(r"[a-z]", password):
        return 'Password must contain at least one lowercase letter.'
    if not re.search(r"[A-Z]", password):
        return 'Password must contain at least one uppercase letter.'
    if not re.search(r"[0-9]", password):
        return 'Password must contain at least one number.'
    if not re.search(r"[!@#$%^&*(),.?\":{}|<>_]", password):
        return 'Password must contain at least one special character.'
    return None


def get_client_ip():
    """Returns client IP address safely."""
    forwarded = request.headers.get('X-Forwarded-For', '')
    if forwarded:
        return forwarded.split(',')[0].strip()[:64]
    return (request.remote_addr or '127.0.0.1')[:64]


def check_login_lockout(email):
    """Checks server-side lockout for (IP, email). Returns remaining seconds or 0."""
    ip = get_client_ip()
    norm_email = (email or '').strip().lower()
    if not norm_email:
        return 0
    attempt = LoginAttempt.query.filter_by(ip_address=ip, email=norm_email).first()
    if not attempt or not attempt.locked_until:
        return 0
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if attempt.locked_until > now:
        return max(1, int((attempt.locked_until - now).total_seconds()))
    return 0


def record_failed_login(email):
    """Increments server-side failure count and applies exponential backoff lock starting at 5 failures."""
    ip = get_client_ip()
    norm_email = (email or '').strip().lower()
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    attempt = LoginAttempt.query.filter_by(ip_address=ip, email=norm_email).first()
    if not attempt:
        attempt = LoginAttempt(ip_address=ip, email=norm_email, failed_count=0, last_attempt_at=now)
        db.session.add(attempt)

    attempt.failed_count += 1
    attempt.last_attempt_at = now

    lock_seconds = 0
    if attempt.failed_count >= 5:
        exponent = attempt.failed_count - 5
        lock_seconds = min(30 * (2 ** exponent), 1800)  # 30s, 60s, 120s ... up to 30 min
        attempt.locked_until = now + timedelta(seconds=lock_seconds)

    db.session.commit()
    return attempt.failed_count, lock_seconds


def clear_failed_logins(email):
    """Clears server-side failed login counters after successful authentication."""
    ip = get_client_ip()
    norm_email = (email or '').strip().lower()
    attempt = LoginAttempt.query.filter_by(ip_address=ip, email=norm_email).first()
    if attempt:
        db.session.delete(attempt)
        db.session.commit()


def get_captcha_context():
    """Returns template context for active captcha provider (turnstile | hcaptcha | dev | none)."""
    provider = current_app.config.get('CAPTCHA_PROVIDER', 'dev')
    if provider == 'turnstile' and current_app.config.get('TURNSTILE_SITE_KEY') and current_app.config.get('TURNSTILE_SECRET_KEY'):
        return {'provider': 'turnstile', 'site_key': current_app.config['TURNSTILE_SITE_KEY']}
    if provider == 'hcaptcha' and current_app.config.get('HCAPTCHA_SITE_KEY') and current_app.config.get('HCAPTCHA_SECRET_KEY'):
        return {'provider': 'hcaptcha', 'site_key': current_app.config['HCAPTCHA_SITE_KEY']}
    if provider == 'none':
        return {'provider': 'none', 'site_key': ''}
    return {'provider': 'dev', 'site_key': ''}


def verify_captcha_submission(req):
    """Validates Turnstile, hCaptcha, or dev fallback challenge from incoming POST request."""
    ctx = get_captcha_context()
    provider = ctx['provider']
    if provider == 'none':
        return True

    if provider == 'turnstile':
        token = req.form.get('cf-turnstile-response', '').strip()
        if not token:
            return False
        try:
            r = requests.post(
                'https://challenges.cloudflare.com/turnstile/v0/siteverify',
                data={
                    'secret': current_app.config['TURNSTILE_SECRET_KEY'],
                    'response': token,
                    'remoteip': get_client_ip(),
                },
                timeout=4,
            )
            return bool(r.json().get('success'))
        except Exception:
            return False

    if provider == 'hcaptcha':
        token = req.form.get('h-captcha-response', '').strip()
        if not token:
            return False
        try:
            r = requests.post(
                'https://api.hcaptcha.com/siteverify',
                data={
                    'secret': current_app.config['HCAPTCHA_SECRET_KEY'],
                    'response': token,
                },
                timeout=4,
            )
            return bool(r.json().get('success'))
        except Exception:
            return False

    # Dev fallback verification
    user_answer = req.form.get('security_answer', '').strip()
    correct_answer = session.get('security_challenge_a')
    return bool(correct_answer and user_answer == correct_answer)


def process_and_save_avatar(file_storage, upload_dir, max_bytes=2 * 1024 * 1024):
    """Validates raster image via Pillow, strips EXIF metadata, re-encodes as PNG, and saves under UUID filename."""
    ext = os.path.splitext(file_storage.filename or '')[1].lower()
    if ext == '.svg':
        raise ValueError('SVG uploads are blocked for security. Please choose an SVG preset or upload a PNG/JPG/WebP/GIF.')
    if ext not in {'.png', '.jpg', '.jpeg', '.webp', '.gif'}:
        raise ValueError('Unsupported file type. Allowed formats: PNG, JPG, JPEG, WEBP, GIF.')

    raw_bytes = file_storage.stream.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise ValueError('Avatar image exceeds the 2MB maximum size limit.')
    if not raw_bytes:
        raise ValueError('Uploaded image file is empty.')

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img_check:
            img_check.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            img = img.convert('RGBA')
            img.thumbnail((512, 512))
            clean_img = Image.new('RGBA', img.size)
            clean_img.paste(img)

            os.makedirs(upload_dir, exist_ok=True)
            filename = f"{uuid.uuid4().hex}.png"
            dest_path = os.path.join(upload_dir, filename)
            clean_img.save(dest_path, format='PNG', optimize=True)
            return f"uploads/avatars/{filename}"
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError('Invalid or corrupted image file.') from exc


def process_and_save_receipt(file_storage, upload_dir, max_bytes=5 * 1024 * 1024):
    """Validates a receipt upload (PNG/JPG/WEBP via Pillow re-encode or strict PDF header) and saves safely."""
    raw_name = os.path.basename(file_storage.filename or '').strip()
    ext = os.path.splitext(raw_name)[1].lower()
    allowed_exts = {'.png', '.jpg', '.jpeg', '.webp', '.pdf'}
    if ext not in allowed_exts:
        raise ValueError('Unsupported receipt format. Allowed: PNG, JPG, JPEG, WEBP, PDF.')

    raw_bytes = file_storage.stream.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise ValueError('Receipt file exceeds the 5MB maximum size limit.')
    if not raw_bytes:
        raise ValueError('Uploaded receipt file is empty.')

    os.makedirs(upload_dir, exist_ok=True)
    safe_original = (raw_name or f'receipt{ext}')[:200]

    if ext == '.pdf':
        if not raw_bytes.startswith(b'%PDF-'):
            raise ValueError('Invalid PDF receipt file.')
        stored_name = f"{uuid.uuid4().hex}.pdf"
        dest_path = os.path.join(upload_dir, stored_name)
        with open(dest_path, 'wb') as fh:
            fh.write(raw_bytes)
        return {
            'stored_filename': stored_name,
            'original_filename': safe_original,
            'content_type': 'application/pdf',
            'size_bytes': len(raw_bytes),
        }

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img_check:
            img_check.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img).convert('RGBA')
            img.thumbnail((2000, 2000))
            clean_img = Image.new('RGBA', img.size)
            clean_img.paste(img)
            buf = io.BytesIO()
            clean_img.save(buf, format='PNG', optimize=True)
            data = buf.getvalue()
            stored_name = f"{uuid.uuid4().hex}.png"
            dest_path = os.path.join(upload_dir, stored_name)
            with open(dest_path, 'wb') as fh:
                fh.write(data)
            return {
                'stored_filename': stored_name,
                'original_filename': safe_original,
                'content_type': 'image/png',
                'size_bytes': len(data),
            }
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError('Invalid or corrupted receipt image.') from exc
