"""Web authentication, verification, password reset, profile, and account deletion routes."""

import json
import random
from datetime import datetime
from urllib.parse import urlparse

from flask import (
    Blueprint,
    Response,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user

from forms.login_form import LoginForm
from forms.register_form import RegisterForm
from models.budget import Budget
from models.expense import Expense
from repositories.user_repository import UserRepository
from services.audit_service import AuditService
from services.auth_service import AuthService
from services.export_service import build_gdpr_export
from utils.cache import invalidate_user_cache
from utils.finance import get_current_rates, month_date_bounds
from utils.security import (
    check_login_lockout,
    clear_failed_logins,
    limiter,
    process_and_save_avatar,
    record_failed_login,
    validate_password_complexity,
)
from utils.spa import render_spa_or_template, spa_available

auth_bp = Blueprint('auth', __name__)

ALLOWED_PRESET_AVATARS = {
    'logo.png',
    'avatar-1.svg',
    'avatar-2.svg',
    'avatar-3.svg',
    'avatar-4.svg',
    'avatar-5.svg',
    'avatar-6.svg',
}


def generate_security_challenge() -> str:
    """Generates a random math problem for dev fallback captcha and saves answer in session."""
    num1 = random.randint(1, 10)
    num2 = random.randint(1, 10)
    operator = random.choice(['+', '-', '*'])
    ans = num1 + num2 if operator == '+' else (num1 - num2 if operator == '-' else num1 * num2)
    question = f"What is {num1} {operator} {num2}?"
    session['security_challenge_q'] = question
    session['security_challenge_a'] = str(ans)
    return question


def _is_safe_redirect(target: str | None) -> bool:
    if not target or '\\' in target or '\r' in target or '\n' in target or target.startswith('//'):
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith('/')


@auth_bp.route('/refresh-captcha', methods=['GET'])
def refresh_captcha():
    """Returns a fresh dev fallback challenge as JSON."""
    return jsonify({'question': generate_security_challenge()})


@auth_bp.route('/register', methods=['GET', 'POST'])
@limiter.limit("15 per minute")
def register():
    """Register a new user, supporting multi-account creation (max 5)."""
    add_account = bool(request.args.get('add_account'))
    if current_user.is_authenticated and not add_account:
        return redirect(url_for('dashboard.index'))

    form = RegisterForm()
    if request.method == 'POST':
        if form.validate_on_submit():
            logged_in_ids = session.get('logged_in_user_ids', [])
            if not isinstance(logged_in_ids, list):
                logged_in_ids = []

            if add_account and len(logged_in_ids) >= 5:
                flash('Maximum of 5 logged-in bank accounts reached. Please sign out of an account first.', 'danger')
                return redirect(url_for('dashboard.index'))

            try:
                user, _token = AuthService.register_user(
                    username=form.username.data,
                    email=form.email.data,
                    password=form.password.data,
                    currency=form.currency.data or 'INR',
                    bank_name=form.bank_name.data or 'Primary Bank',
                    send_mail=True,
                )
            except ValueError as err:
                flash(str(err), 'danger')
                return render_template('register.html', form=form)

            if add_account:
                if user.id not in logged_in_ids:
                    logged_in_ids.append(user.id)
                session['logged_in_user_ids'] = logged_in_ids
                login_user(user)
                flash(f'Account created and added successfully! Switched to {user.username} ({user.bank_name}).', 'success')
                return redirect(url_for('dashboard.index'))

            flash('Registration successful! Check your email to verify your address, or sign in now.', 'success')
            return redirect(url_for('auth.login'))

    return render_spa_or_template('register.html', form=form)


@auth_bp.route('/verify-email/<string:token>', methods=['GET'])
def verify_email(token: str):
    """Confirms a user's email address from a signed link."""
    try:
        user = AuthService.verify_email_token(token)
        flash(f'Email verified for {user.username}! Thank you.', 'success')
    except ValueError as err:
        flash(str(err), 'danger')
    if current_user.is_authenticated:
        return redirect(url_for('auth.profile'))
    return redirect(url_for('auth.login'))


@auth_bp.route('/forgot-password', methods=['GET', 'POST'])
@limiter.limit("10 per minute")
def forgot_password():
    """Initiates a password reset email with a signed expiring link."""
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip().lower()
        if email:
            AuthService.request_password_reset(email, send_mail=True)
        flash('If an account matches that email, a password reset link has been sent.', 'info')
        return redirect(url_for('auth.login'))
    return render_spa_or_template('forgot_password.html')


@auth_bp.route('/reset-password/<string:token>', methods=['GET', 'POST'])
def reset_password(token: str):
    """Sets a new password using a signed reset token."""
    if request.method == 'POST':
        password = (request.form.get('password') or '').strip()
        confirm = (request.form.get('confirm_password') or '').strip()
        if password != confirm:
            flash('Passwords must match.', 'danger')
            return render_template('reset_password.html', token=token)
        try:
            AuthService.confirm_password_reset(token, password)
            flash('Your password has been reset. You may now sign in.', 'success')
            return redirect(url_for('auth.login'))
        except ValueError as err:
            flash(str(err), 'danger')
    return render_spa_or_template('reset_password.html', token=token)


@auth_bp.route('/login', methods=['GET', 'POST'])
@limiter.limit("20 per minute")
def login():
    """Login an existing user with server-side IP+email throttling, exponential backoff, and env captcha."""
    add_account = bool(request.args.get('add_account'))
    if current_user.is_authenticated and not add_account:
        return redirect(url_for('dashboard.index'))

    form = LoginForm()

    if request.method == 'POST':
        submitted_email = (request.form.get('email') or '').strip().lower()
        remaining = check_login_lockout(submitted_email)
        if remaining > 0:
            flash(f'Too many failed login attempts. Please try again in {remaining} seconds.', 'danger')
            return render_spa_or_template('login.html', status_code=429, form=form)

        if form.validate_on_submit():
            user = UserRepository.get_by_email(form.email.data)
            if user and user.check_password(form.password.data):
                if current_app.config.get('REQUIRE_EMAIL_VERIFICATION') and not user.email_verified:
                    flash('Please verify your email address before signing in.', 'warning')
                    return render_template('login.html', form=form), 403

                clear_failed_logins(user.email)
                logged_in_ids = session.get('logged_in_user_ids', [])
                if not isinstance(logged_in_ids, list):
                    logged_in_ids = []
                if user.id not in logged_in_ids:
                    if len(logged_in_ids) >= 5:
                        flash('Maximum of 5 logged-in bank accounts reached. Please sign out of an account before adding another.', 'danger')
                        return redirect(url_for('dashboard.index'))
                    logged_in_ids.append(user.id)
                session['logged_in_user_ids'] = logged_in_ids

                login_user(user, remember=form.remember.data)
                AuditService.log_event('login_success', user_id=user.id)
                current_app.logger.info("User login", extra={'extra_fields': {'user_id': user.id}})
                next_page = request.args.get('next')
                flash(f'Welcome back, {user.username}!', 'success')
                if _is_safe_redirect(next_page):
                    return redirect(next_page)
                return redirect(url_for('dashboard.index'))
            else:
                attempts, lock_secs = record_failed_login(submitted_email)
                AuditService.log_event(
                    'login_failed',
                    user_id=user.id if user else None,
                    details={'email': submitted_email, 'attempts': attempts, 'lock_secs': lock_secs},
                )
                if lock_secs > 0:
                    flash(f'Too many failed login attempts. Account locked for {lock_secs} seconds.', 'danger')
                else:
                    flash(f'Invalid email or password. Attempt {attempts} of 5.', 'danger')

    return render_spa_or_template('login.html', form=form)


@auth_bp.route('/logout', methods=['POST'])
@login_required
def logout():
    """Logout the current user via CSRF-protected POST, switching to another logged-in account if available."""
    logged_in_ids = session.get('logged_in_user_ids', [])
    if not isinstance(logged_in_ids, list):
        logged_in_ids = []
    current_id = current_user.id

    if current_id in logged_in_ids:
        logged_in_ids.remove(current_id)
        session['logged_in_user_ids'] = logged_in_ids

    AuditService.log_event('logout', user_id=current_id)
    logout_user()

    while logged_in_ids:
        next_user = UserRepository.get_by_id(logged_in_ids[0])
        if next_user:
            login_user(next_user)
            flash(f'Signed out of previous account. Switched to {next_user.username} ({next_user.bank_name}).', 'info')
            return redirect(url_for('dashboard.index'))
        logged_in_ids.pop(0)
        session['logged_in_user_ids'] = logged_in_ids

    flash('You have been logged out successfully.', 'info')
    return redirect(url_for('auth.login'))


@auth_bp.route('/logout-all', methods=['POST'])
@login_required
def logout_all():
    """Logout all logged-in accounts via CSRF-protected POST."""
    AuditService.log_event('logout_all', user_id=current_user.id)
    session.pop('logged_in_user_ids', None)
    logout_user()
    flash('Logged out of all accounts successfully.', 'info')
    return redirect(url_for('auth.login'))


@auth_bp.route('/switch-account/<int:user_id>', methods=['GET'])
@login_required
def switch_account(user_id: int):
    """Switch active user account among logged-in sessions."""
    logged_in_ids = session.get('logged_in_user_ids', [])
    if user_id not in logged_in_ids:
        flash('Account not found in active sessions.', 'danger')
        return redirect(url_for('dashboard.index'))

    user = UserRepository.get_by_id(user_id)
    if user:
        login_user(user)
        AuditService.log_event('account_switched', user_id=user.id)
        flash(f'Switched to account: {user.username} ({user.bank_name})', 'success')
    return redirect(url_for('dashboard.index'))


@auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    """View and update user profile settings with Pillow-validated avatar uploads."""
    now = datetime.now()
    current_month = now.month
    current_year = now.year
    rates = get_current_rates()

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip().lower()
        profile_pic = request.form.get('profile_pic', current_user.profile_pic).strip()
        password = request.form.get('password', '').strip()
        currency = request.form.get('currency', current_user.currency or 'USD').strip().upper()
        bank_name = request.form.get('bank_name', current_user.bank_name or 'Primary Bank').strip()

        if not username or not email:
            flash('Username and email are required.', 'danger')
            return redirect(url_for('auth.profile'))

        if len(username) < 3 or len(username) > 30:
            flash('Username must be between 3 and 30 characters.', 'danger')
            return redirect(url_for('auth.profile'))

        if '@' not in email or '.' not in email.split('@')[-1] or len(email) > 120:
            flash('Please enter a valid email address.', 'danger')
            return redirect(url_for('auth.profile'))

        if currency not in rates:
            flash('Unsupported currency selected.', 'danger')
            return redirect(url_for('auth.profile'))

        if not bank_name:
            bank_name = 'Primary Bank'

        if username != current_user.username and UserRepository.get_by_username(username):
            flash('Username is already taken.', 'danger')
            return redirect(url_for('auth.profile'))

        if email != current_user.email and UserRepository.get_by_email(email):
            flash('Email address is already in use.', 'danger')
            return redirect(url_for('auth.profile'))

        avatar_file = request.files.get('avatar_file')
        if avatar_file and avatar_file.filename != '':
            try:
                saved_rel_path = process_and_save_avatar(
                    avatar_file,
                    current_app.config['AVATAR_UPLOAD_DIR'],
                    current_app.config.get('AVATAR_MAX_BYTES', 2 * 1024 * 1024),
                )
                current_user.profile_pic = saved_rel_path
            except ValueError as err:
                flash(str(err), 'danger')
                return redirect(url_for('auth.profile'))
        elif profile_pic and (profile_pic in ALLOWED_PRESET_AVATARS or profile_pic == current_user.profile_pic):
            current_user.profile_pic = profile_pic

        current_user.username = username
        current_user.email = email
        current_user.currency = currency
        current_user.bank_name = bank_name[:100]

        if password:
            current_password = request.form.get('current_password', '').strip()
            if not current_password or not current_user.check_password(current_password):
                flash('Please enter your correct current password to set a new password.', 'danger')
                return redirect(url_for('auth.profile'))
            pw_err = validate_password_complexity(password)
            if pw_err:
                flash(pw_err, 'danger')
                return redirect(url_for('auth.profile'))
            current_user.set_password(password)
            AuditService.log_event('password_changed', user_id=current_user.id)

        UserRepository.save(current_user)
        invalidate_user_cache(current_user.id)
        AuditService.log_event('profile_updated', user_id=current_user.id)
        flash('Your profile has been updated successfully!', 'success')
        return redirect(url_for('auth.profile'))

    if spa_available():
        return render_spa_or_template('profile.html')

    total_logs = Expense.query.filter_by(user_id=current_user.id).count()
    start_date, end_date = month_date_bounds(current_year, current_month)
    monthly_expenses = Expense.query.filter(
        Expense.user_id == current_user.id,
        Expense.date >= start_date,
        Expense.date < end_date,
    ).all()
    monthly_spent = sum(exp.amount_in(current_user.currency, rates) for exp in monthly_expenses)
    active_budgets = Budget.query.filter_by(
        user_id=current_user.id, month=current_month, year=current_year
    ).count()

    return render_template(
        'profile.html',
        total_logs=total_logs,
        monthly_spent=monthly_spent,
        active_budgets=active_budgets,
    )


@auth_bp.route('/export-data', methods=['GET'])
@login_required
def export_gdpr_data():
    """Downloads full GDPR JSON export of user account & financial data."""
    payload = build_gdpr_export(current_user)
    return Response(
        json.dumps(payload, indent=2),
        mimetype='application/json',
        headers={'Content-Disposition': f'attachment; filename=expense_tracker_gdpr_user_{current_user.id}.json'},
    )


@auth_bp.route('/delete-account', methods=['POST'])
@login_required
def delete_account():
    """Permanently purge the user account, budgets, and expenses after password confirmation."""
    password = request.form.get('password', '').strip()
    if not password:
        flash('Please enter your password to confirm account deletion.', 'danger')
        return redirect(url_for('auth.profile'))

    deleted_id = current_user.id
    user = UserRepository.get_by_id(deleted_id)
    if not user:
        logout_user()
        return redirect(url_for('dashboard.landing'))

    try:
        AuthService.delete_user_account(user, password)
    except ValueError as err:
        flash(str(err), 'danger')
        return redirect(url_for('auth.profile'))

    logged_in_ids = session.get('logged_in_user_ids', [])
    if isinstance(logged_in_ids, list) and deleted_id in logged_in_ids:
        logged_in_ids.remove(deleted_id)
        session['logged_in_user_ids'] = logged_in_ids

    logout_user()

    if isinstance(logged_in_ids, list):
        while logged_in_ids:
            next_user = UserRepository.get_by_id(logged_in_ids[0])
            if next_user:
                login_user(next_user)
                flash(f'Account permanently deleted. Switched to {next_user.username} ({next_user.bank_name}).', 'success')
                return redirect(url_for('dashboard.index'))
            logged_in_ids.pop(0)
            session['logged_in_user_ids'] = logged_in_ids

    flash('Your account and all associated data have been permanently deleted.', 'success')
    return redirect(url_for('dashboard.landing'))
