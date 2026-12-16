"""Versioned REST API v1 (/api/v1) with JWT + session auth, pagination, filtering, and OpenAPI docs."""

import os
from datetime import datetime

import jwt
from flask import Blueprint, current_app, g, jsonify, request, send_file, session
from flask_login import login_user, logout_user
from flask_wtf.csrf import validate_csrf
from pydantic import ValidationError
from wtforms import ValidationError as WTFValidationError

from models.user import User
from repositories.expense_repository import ExpenseRepository
from repositories.user_repository import UserRepository
from services.audit_service import AuditService
from services.auth_service import AuthService
from services.budget_service import BudgetService
from services.category_tag_service import CategoryTagService
from services.dashboard_service import DashboardService
from services.expense_service import ExpenseService
from services.export_service import build_gdpr_export
from services.goal_service import GoalService
from services.income_service import IncomeService
from services.recurring_service import RecurringService
from utils.cache import invalidate_user_cache
from utils.finance import get_current_rates, get_exchange_rates_snapshot
from utils.jwt_auth import (
    api_auth_required,
    create_token_pair,
    decode_token,
    revoke_token_payload,
)
from utils.schemas import (
    BudgetSetSchema,
    CustomCategorySchema,
    DeleteAccountSchema,
    ExpenseCreateSchema,
    ExpenseUpdateSchema,
    ForgotPasswordSchema,
    GoalContributionSchema,
    IncomeCreateSchema,
    IncomeUpdateSchema,
    LoginApiSchema,
    ProfileUpdateSchema,
    RecurringCreateSchema,
    RecurringUpdateSchema,
    RefreshTokenSchema,
    RegisterApiSchema,
    ResetPasswordSchema,
    SavingsGoalCreateSchema,
    SavingsGoalUpdateSchema,
    TagCreateSchema,
    VerifyEmailSchema,
    extract_json_dict,
)
from utils.security import (
    check_login_lockout,
    clear_failed_logins,
    limiter,
    process_and_save_avatar,
    record_failed_login,
    validate_password_complexity,
)

api_v1_bp = Blueprint('api_v1', __name__, url_prefix='/api/v1')

_PUBLIC_STATELESS_V1_ENDPOINTS = {
    'api_v1.register_v1',
    'api_v1.login_v1',
    'api_v1.refresh_v1',
    'api_v1.verify_email_v1',
    'api_v1.forgot_password_v1',
    'api_v1.reset_password_v1',
}


@api_v1_bp.before_request
def _protect_cookie_v1_mutations():
    """Require CSRF token on unsafe /api/v1 requests using cookie auth instead of Bearer JWT."""
    if request.method not in {'POST', 'PUT', 'PATCH', 'DELETE'}:
        return None
    if current_app.config.get('TESTING') or not current_app.config.get('WTF_CSRF_ENABLED', True):
        return None
    if request.endpoint in _PUBLIC_STATELESS_V1_ENDPOINTS:
        return None
    auth_header = request.headers.get('Authorization', '').strip()
    if auth_header.lower().startswith('bearer '):
        return None
    csrf_tok = (
        request.headers.get('X-CSRFToken')
        or request.headers.get('X-CSRF-Token')
        or request.form.get('csrf_token')
    )
    try:
        validate_csrf(csrf_tok)
    except WTFValidationError:
        return _error_response('CSRFError', 'CSRF token missing or invalid for cookie-authenticated request.', 400)
    return None


def _error_response(error: str, message: str, status: int = 400, details: object = None):
    payload: dict[str, object] = {'error': error, 'message': message}
    if details is not None:
        payload['details'] = details
    return jsonify(payload), status


def _pydantic_error(exc: ValidationError):
    details = [
        {'field': '.'.join(str(x) for x in err['loc']), 'message': err['msg']}
        for err in exc.errors()
    ]
    return _error_response('ValidationError', 'Request validation failed.', 400, details=details)


def _parse_body(schema_cls):
    """Parses JSON dict body into a Pydantic schema or returns a 400 error tuple."""
    try:
        raw = extract_json_dict(request)
        return schema_cls(**raw), None
    except ValueError as exc:
        return None, _error_response('ValidationError', str(exc), 400)
    except ValidationError as exc:
        return None, _pydantic_error(exc)


def _current_api_user() -> User:
    return g._resolved_api_user


def _serialize_user(user: User) -> dict:
    return {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'currency': user.currency,
        'currency_symbol': user.currency_symbol,
        'bank_name': user.bank_name,
        'profile_pic': user.profile_pic,
        'avatar_url_path': user.avatar_url_path,
        'email_verified': bool(user.email_verified),
        'created_at': user.created_at.strftime('%Y-%m-%d %H:%M:%S') if user.created_at else None,
    }


# ---------------------------------------------------------------------------
# Auth & Account Lifecycle (/api/v1/auth, /api/v1/account)
# ---------------------------------------------------------------------------

@api_v1_bp.route('/auth/register', methods=['POST'])
@limiter.limit("15 per minute")
def register_v1():
    """Register a new user and return JWT access + refresh tokens.
    ---
    tags:
      - Auth
    requestBody:
      required: true
    responses:
      201:
        description: User registered successfully
      400:
        description: Validation error
    """
    payload, err = _parse_body(RegisterApiSchema)
    if err:
        return err

    try:
        user, _verify_token = AuthService.register_user(
            username=payload.username,
            email=payload.email,
            password=payload.password,
            currency=payload.currency,
            bank_name=payload.bank_name or 'Primary Bank',
            send_mail=True,
        )
    except ValueError as exc:
        return _error_response('RegistrationError', str(exc), 400)

    tokens = create_token_pair(user)
    login_user(user)
    ids = session.get('logged_in_user_ids', [])
    if not isinstance(ids, list):
        ids = []
    if user.id not in ids and len(ids) < 5:
        ids.append(user.id)
        session['logged_in_user_ids'] = ids
    return jsonify({'user': _serialize_user(user), **tokens}), 201


@api_v1_bp.route('/auth/login', methods=['POST'])
@limiter.limit("20 per minute")
def login_v1():
    """Authenticate credentials with server-side lockout and issue JWT token pair.
    ---
    tags:
      - Auth
    responses:
      200:
        description: JWT token pair issued
      401:
        description: Invalid credentials
      429:
        description: Too many failed attempts
    """
    payload, err = _parse_body(LoginApiSchema)
    if err:
        return err

    email = payload.email.strip().lower()
    remaining = check_login_lockout(email)
    if remaining > 0:
        return _error_response(
            'AccountLocked',
            f'Too many failed login attempts. Try again in {remaining} seconds.',
            429,
        )

    user = UserRepository.get_by_email(email)
    if not user or not user.check_password(payload.password):
        attempts, lock_secs = record_failed_login(email)
        AuditService.log_event(
            'api_login_failed',
            user_id=user.id if user else None,
            details={'email': email, 'attempts': attempts, 'lock_secs': lock_secs},
        )
        if lock_secs > 0:
            return _error_response(
                'AccountLocked',
                f'Too many failed login attempts. Locked for {lock_secs} seconds.',
                429,
            )
        return _error_response('InvalidCredentials', 'Invalid email or password.', 401)

    if current_app.config.get('REQUIRE_EMAIL_VERIFICATION') and not user.email_verified:
        return _error_response(
            'EmailNotVerified',
            'Please verify your email address before signing in.',
            403,
        )

    clear_failed_logins(email)
    AuditService.log_event('api_login_success', user_id=user.id)
    login_user(user)
    ids = session.get('logged_in_user_ids', [])
    if not isinstance(ids, list):
        ids = []
    if user.id not in ids and len(ids) < 5:
        ids.append(user.id)
        session['logged_in_user_ids'] = ids
    tokens = create_token_pair(user)
    return jsonify({'user': _serialize_user(user), **tokens})


@api_v1_bp.route('/auth/refresh', methods=['POST'])
def refresh_v1():
    """Rotate refresh token and return a new JWT access + refresh token pair.
    ---
    tags:
      - Auth
    responses:
      200:
        description: Rotated token pair
      401:
        description: Invalid or revoked refresh token
    """
    payload, err = _parse_body(RefreshTokenSchema)
    if err:
        return err

    try:
        decoded = decode_token(payload.refresh_token, expected_type='refresh')
        user = UserRepository.get_by_id(int(decoded['sub']))
        if not user:
            return _error_response('Unauthorized', 'Account not found.', 401)
    except jwt.ExpiredSignatureError:
        return _error_response('TokenExpired', 'Refresh token has expired.', 401)
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        return _error_response('InvalidToken', str(exc), 401)

    revoke_token_payload(decoded)
    tokens = create_token_pair(user)
    return jsonify({'user': _serialize_user(user), **tokens})


@api_v1_bp.route('/auth/logout', methods=['POST'])
@api_auth_required
def logout_v1():
    """Revoke current access token and optional refresh token in request body."""
    if hasattr(g, 'jwt_payload') and isinstance(g.jwt_payload, dict):
        revoke_token_payload(g.jwt_payload)

    try:
        raw = extract_json_dict(request)
    except ValueError as exc:
        return _error_response('ValidationError', str(exc), 400)
    refresh_tok = str(raw.get('refresh_token') or '').strip()
    if refresh_tok:
        try:
            dec = decode_token(refresh_tok, expected_type='refresh')
            revoke_token_payload(dec)
        except jwt.PyJWTError:
            pass

    AuditService.log_event('api_logout', user_id=_current_api_user().id)
    logout_user()
    return jsonify({'success': True})


@api_v1_bp.route('/auth/me', methods=['GET'])
@api_auth_required
def me_v1():
    """Return authenticated user profile and active rate timestamp."""
    return jsonify({'user': _serialize_user(_current_api_user())})


@api_v1_bp.route('/auth/verify-email', methods=['POST'])
def verify_email_v1():
    """Confirm user email ownership using signed token."""
    payload, err = _parse_body(VerifyEmailSchema)
    if err:
        return err

    try:
        user = AuthService.verify_email_token(payload.token)
    except ValueError as exc:
        return _error_response('VerificationError', str(exc), 400)
    return jsonify({'success': True, 'user': _serialize_user(user)})


@api_v1_bp.route('/auth/forgot-password', methods=['POST'])
@limiter.limit("10 per minute")
def forgot_password_v1():
    """Issue a password reset email if the account exists."""
    payload, err = _parse_body(ForgotPasswordSchema)
    if err:
        return err

    AuthService.request_password_reset(payload.email, send_mail=True)
    return jsonify({
        'success': True,
        'message': 'If that email exists, a reset link has been sent.',
    })


@api_v1_bp.route('/auth/reset-password', methods=['POST'])
def reset_password_v1():
    """Reset account password with signed token."""
    payload, err = _parse_body(ResetPasswordSchema)
    if err:
        return err

    try:
        AuthService.confirm_password_reset(payload.token, payload.password)
    except ValueError as exc:
        return _error_response('ResetPasswordError', str(exc), 400)
    return jsonify({'success': True})


@api_v1_bp.route('/account/profile', methods=['PATCH'])
@api_auth_required
def update_profile_v1():
    """Update profile settings, display currency, bank label, or password."""
    user = _current_api_user()
    payload, err = _parse_body(ProfileUpdateSchema)
    if err:
        return err

    if payload.username and payload.username.strip() != user.username:
        if UserRepository.get_by_username(payload.username.strip()):
            return _error_response('Conflict', 'Username is already taken.', 409)
        user.username = payload.username.strip()

    if payload.email and payload.email.strip().lower() != user.email:
        if UserRepository.get_by_email(payload.email.strip().lower()):
            return _error_response('Conflict', 'Email is already in use.', 409)
        user.email = payload.email.strip().lower()
        user.email_verified = False

    if payload.currency:
        user.currency = payload.currency
    if payload.bank_name is not None:
        user.bank_name = payload.bank_name.strip()[:100] or 'Primary Bank'
    if payload.profile_pic is not None:
        allowed_presets = {'logo.png', 'avatar-1.svg', 'avatar-2.svg', 'avatar-3.svg', 'avatar-4.svg', 'avatar-5.svg', 'avatar-6.svg'}
        if payload.profile_pic in allowed_presets:
            user.profile_pic = payload.profile_pic

    if payload.new_password:
        if not payload.current_password or not user.check_password(payload.current_password):
            return _error_response('ValidationError', 'Current password is incorrect.', 400)
        err = validate_password_complexity(payload.new_password)
        if err:
            return _error_response('ValidationError', err, 400)
        user.set_password(payload.new_password)
        AuditService.log_event('password_changed', user_id=user.id)

    UserRepository.save(user)
    invalidate_user_cache(user.id)
    AuditService.log_event('profile_updated', user_id=user.id)
    return jsonify({'user': _serialize_user(user)})


@api_v1_bp.route('/account/avatar', methods=['POST'])
@api_auth_required
def upload_avatar_v1():
    """Upload a Pillow-validated raster avatar (2 MB limit; SVGs blocked)."""
    user = _current_api_user()
    file = request.files.get('avatar_file')
    if not file or not file.filename:
        return _error_response('ValidationError', 'No avatar file provided.', 400)
    try:
        rel_path = process_and_save_avatar(
            file,
            current_app.config['AVATAR_UPLOAD_DIR'],
            int(current_app.config.get('AVATAR_MAX_BYTES', 2 * 1024 * 1024)),
        )
    except ValueError as exc:
        return _error_response('UploadError', str(exc), 400)

    user.profile_pic = rel_path
    UserRepository.save(user)
    invalidate_user_cache(user.id)
    return jsonify({'user': _serialize_user(user)})


@api_v1_bp.route('/account/export', methods=['GET'])
@api_auth_required
def gdpr_export_v1():
    """Download complete GDPR archive of user data as JSON."""
    data = build_gdpr_export(_current_api_user())
    return jsonify(data)


@api_v1_bp.route('/account', methods=['DELETE'])
@api_auth_required
def delete_account_v1():
    """Permanently delete user account and all personal data after password verification."""
    user = _current_api_user()
    payload, err = _parse_body(DeleteAccountSchema)
    if err:
        return err

    deleted_id = user.id
    try:
        AuthService.delete_user_account(user, payload.password)
    except ValueError as exc:
        return _error_response('Forbidden', str(exc), 403)

    logged_in_ids = session.get('logged_in_user_ids', [])
    if isinstance(logged_in_ids, list) and deleted_id in logged_in_ids:
        logged_in_ids.remove(deleted_id)
        session['logged_in_user_ids'] = logged_in_ids
    logout_user()
    return jsonify({'success': True})


@api_v1_bp.route('/accounts', methods=['GET'])
@api_auth_required
def list_session_accounts_v1():
    """List accounts currently linked in this session (max 5)."""
    user = _current_api_user()
    ids = session.get('logged_in_user_ids', [])
    if not isinstance(ids, list) or user.id not in ids:
        ids = [user.id]
    accounts = []
    for uid in ids:
        acct = UserRepository.get_by_id(int(uid))
        if acct:
            accounts.append({**_serialize_user(acct), 'is_active': acct.id == user.id})
    return jsonify({'accounts': accounts})


@api_v1_bp.route('/accounts/switch', methods=['POST'])
@api_auth_required
def switch_session_account_v1():
    """Switch active session user among linked accounts."""
    try:
        raw = extract_json_dict(request)
    except ValueError as exc:
        return _error_response('ValidationError', str(exc), 400)
    target_id = raw.get('user_id')
    ids = session.get('logged_in_user_ids', [])
    if not isinstance(target_id, int) or target_id not in ids:
        return _error_response('NotFound', 'Account not found in active sessions.', 404)
    target = UserRepository.get_by_id(target_id)
    if not target:
        return _error_response('NotFound', 'Account not found.', 404)
    login_user(target)
    AuditService.log_event('account_switched', user_id=target.id)
    return jsonify({'user': _serialize_user(target)})


@api_v1_bp.route('/audit-logs', methods=['GET'])
@api_auth_required
def audit_logs_v1():
    """Return security audit trail entries for the authenticated user."""
    limit = min(max(request.args.get('limit', 50, type=int), 1), 200)
    return jsonify({'items': AuditService.list_for_user(_current_api_user().id, limit=limit)})


# ---------------------------------------------------------------------------
# Expenses & Receipt Attachments (/api/v1/expenses)
# ---------------------------------------------------------------------------

@api_v1_bp.route('/expenses', methods=['GET'])
@api_auth_required
def list_expenses_v1():
    """Paginated and filtered expenses for authenticated user.
    ---
    tags:
      - Expenses
    responses:
      200:
        description: Paginated expense list
    """
    user = _current_api_user()
    rates = get_current_rates()
    page = max(request.args.get('page', 1, type=int), 1)
    per_page = min(max(request.args.get('per_page', 20, type=int), 1), 100)

    query, _filters = ExpenseRepository.build_filtered_query(user.id, request.args, user.currency, rates)
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    items = [ExpenseService.serialize_expense(e, user.currency, rates) for e in pagination.items]
    return jsonify({
        'items': items,
        'meta': {
            'page': pagination.page,
            'per_page': pagination.per_page,
            'total': pagination.total,
            'pages': pagination.pages,
        },
    })


@api_v1_bp.route('/expenses', methods=['POST'])
@api_auth_required
def create_expense_v1():
    """Create a new expense validated via Pydantic."""
    user = _current_api_user()
    payload, err = _parse_body(ExpenseCreateSchema)
    if err:
        return err

    expense, overrun = ExpenseService.create_expense(
        user=user,
        amount=payload.amount,
        currency=payload.currency,
        category=payload.category,
        description=payload.description or '',
        exp_date=payload.date,
        tag_names=payload.tags,
    )
    rates = get_current_rates()
    return jsonify({
        'expense': ExpenseService.serialize_expense(expense, user.currency, rates),
        'budget_overrun': overrun,
    }), 201


@api_v1_bp.route('/expenses/<int:expense_id>', methods=['GET'])
@api_auth_required
def get_expense_v1(expense_id: int):
    """Retrieve a single expense owned by the authenticated user."""
    user = _current_api_user()
    expense = ExpenseRepository.get_for_user(expense_id, user.id)
    if not expense:
        return _error_response('NotFound', 'Expense not found.', 404)
    rates = get_current_rates()
    return jsonify({'expense': ExpenseService.serialize_expense(expense, user.currency, rates)})


@api_v1_bp.route('/expenses/<int:expense_id>', methods=['PUT'])
@api_auth_required
def update_expense_v1(expense_id: int):
    """Update an expense owned by the authenticated user."""
    user = _current_api_user()
    payload, err = _parse_body(ExpenseUpdateSchema)
    if err:
        return err

    try:
        expense, overrun = ExpenseService.update_expense(
            user=user,
            expense_id=expense_id,
            amount=payload.amount,
            currency=payload.currency,
            category=payload.category,
            description=payload.description,
            exp_date=payload.date,
            tag_names=payload.tags,
        )
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)

    rates = get_current_rates()
    return jsonify({
        'expense': ExpenseService.serialize_expense(expense, user.currency, rates),
        'budget_overrun': overrun,
    })


@api_v1_bp.route('/expenses/<int:expense_id>', methods=['DELETE'])
@api_auth_required
def delete_expense_v1(expense_id: int):
    """Delete an expense owned by the authenticated user."""
    user = _current_api_user()
    try:
        ExpenseService.delete_expense(user, expense_id)
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    return jsonify({'success': True})


@api_v1_bp.route('/expenses/<int:expense_id>/receipt', methods=['POST'])
@api_auth_required
def upload_receipt_v1(expense_id: int):
    """Attach a validated image or PDF receipt to an expense."""
    user = _current_api_user()
    file = request.files.get('receipt')
    if not file or not file.filename:
        return _error_response('ValidationError', 'No receipt file uploaded.', 400)
    try:
        att = ExpenseService.attach_receipt(user, expense_id, file)
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    except ValueError as exc:
        return _error_response('UploadError', str(exc), 400)
    return jsonify({'attachment': att.to_dict()}), 201


@api_v1_bp.route('/expenses/<int:expense_id>/receipt/<int:attachment_id>', methods=['GET'])
@api_auth_required
def download_receipt_v1(expense_id: int, attachment_id: int):
    """Serve an uploaded receipt only to the owning user."""
    user = _current_api_user()
    att = ExpenseRepository.get_attachment_for_user(attachment_id, expense_id, user.id)
    if not att:
        return _error_response('NotFound', 'Receipt attachment not found.', 404)
    path = os.path.join(current_app.config['RECEIPT_UPLOAD_DIR'], os.path.basename(att.stored_filename))
    if not os.path.isfile(path):
        return _error_response('NotFound', 'Stored receipt file missing.', 404)
    return send_file(path, mimetype=att.content_type, download_name=att.original_filename)


@api_v1_bp.route('/expenses/<int:expense_id>/receipt/<int:attachment_id>', methods=['DELETE'])
@api_auth_required
def delete_receipt_v1(expense_id: int, attachment_id: int):
    """Delete a receipt attachment owned by the user."""
    user = _current_api_user()
    try:
        ExpenseService.delete_receipt(user, expense_id, attachment_id)
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    return jsonify({'success': True})


# ---------------------------------------------------------------------------
# Incomes (/api/v1/incomes)
# ---------------------------------------------------------------------------

@api_v1_bp.route('/incomes', methods=['GET'])
@api_auth_required
def list_incomes_v1():
    user = _current_api_user()
    rates = get_current_rates()
    page = max(request.args.get('page', 1, type=int), 1)
    per_page = min(max(request.args.get('per_page', 20, type=int), 1), 100)
    from models.income import Income
    query = Income.query.filter_by(user_id=user.id).order_by(Income.date.desc(), Income.id.desc())
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    return jsonify({
        'items': [IncomeService.serialize_income(i, user.currency, rates) for i in pagination.items],
        'meta': {
            'page': pagination.page,
            'per_page': pagination.per_page,
            'total': pagination.total,
            'pages': pagination.pages,
        },
    })


@api_v1_bp.route('/incomes', methods=['POST'])
@api_auth_required
def create_income_v1():
    user = _current_api_user()
    payload, err = _parse_body(IncomeCreateSchema)
    if err:
        return err

    inc = IncomeService.create_income(
        user=user,
        amount=payload.amount,
        currency=payload.currency,
        source=payload.source,
        description=payload.description or '',
        inc_date=payload.date,
    )
    rates = get_current_rates()
    return jsonify({'income': IncomeService.serialize_income(inc, user.currency, rates)}), 201


@api_v1_bp.route('/incomes/<int:income_id>', methods=['PUT'])
@api_auth_required
def update_income_v1(income_id: int):
    user = _current_api_user()
    payload, err = _parse_body(IncomeUpdateSchema)
    if err:
        return err

    try:
        inc = IncomeService.update_income(
            user=user,
            income_id=income_id,
            amount=payload.amount,
            currency=payload.currency,
            source=payload.source,
            description=payload.description,
            inc_date=payload.date,
        )
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    rates = get_current_rates()
    return jsonify({'income': IncomeService.serialize_income(inc, user.currency, rates)})


@api_v1_bp.route('/incomes/<int:income_id>', methods=['DELETE'])
@api_auth_required
def delete_income_v1(income_id: int):
    user = _current_api_user()
    try:
        IncomeService.delete_income(user, income_id)
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    return jsonify({'success': True})


# ---------------------------------------------------------------------------
# Budgets, Categories, Tags (/api/v1/budgets, /categories, /tags)
# ---------------------------------------------------------------------------

@api_v1_bp.route('/budgets', methods=['GET'])
@api_auth_required
def list_budgets_v1():
    user = _current_api_user()
    month = request.args.get('month', type=int)
    year = request.args.get('year', type=int)
    return jsonify({'items': BudgetService.list_budgets(user, month=month, year=year)})


@api_v1_bp.route('/budgets', methods=['POST'])
@api_auth_required
def set_budget_v1():
    user = _current_api_user()
    payload, err = _parse_body(BudgetSetSchema)
    if err:
        return err

    b = BudgetService.set_budget(
        user=user,
        category=payload.category,
        limit=payload.limit,
        currency=payload.currency,
        month=payload.month,
        year=payload.year,
    )
    rates = get_current_rates()
    return jsonify({
        'budget': {
            'id': b.id,
            'category': b.category,
            'limit': round(b.limit_in(user.currency, rates), 2),
            'original_limit': round(b.monthly_limit, 2),
            'currency': b.currency,
            'month': b.month,
            'year': b.year,
        }
    })


@api_v1_bp.route('/budgets/<int:budget_id>', methods=['DELETE'])
@api_auth_required
def delete_budget_v1(budget_id: int):
    user = _current_api_user()
    try:
        BudgetService.delete_budget_by_id(user, budget_id)
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    return jsonify({'success': True})


@api_v1_bp.route('/budgets/by-category/<string:category>', methods=['DELETE'])
@api_auth_required
def delete_budget_by_cat_v1(category: str):
    user = _current_api_user()
    try:
        BudgetService.delete_budget_by_category(user, category)
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    return jsonify({'success': True})


@api_v1_bp.route('/categories', methods=['GET'])
@api_auth_required
def list_categories_v1():
    return jsonify({'items': CategoryTagService.get_all_categories_for_user(_current_api_user().id)})


@api_v1_bp.route('/categories', methods=['POST'])
@api_auth_required
def create_category_v1():
    user = _current_api_user()
    payload, err = _parse_body(CustomCategorySchema)
    if err:
        return err

    try:
        cat = CategoryTagService.create_custom_category(user.id, payload.name, payload.icon, payload.color)
    except ValueError as exc:
        return _error_response('ValidationError', str(exc), 400)
    return jsonify({'category': cat.to_dict()}), 201


@api_v1_bp.route('/categories/<int:category_id>', methods=['PUT'])
@api_auth_required
def update_category_v1(category_id: int):
    user = _current_api_user()
    payload, err = _parse_body(CustomCategorySchema)
    if err:
        return err

    try:
        cat = CategoryTagService.update_custom_category(user.id, category_id, payload.name, payload.icon, payload.color)
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    except ValueError as exc:
        return _error_response('ValidationError', str(exc), 400)
    return jsonify({'category': cat.to_dict()})


@api_v1_bp.route('/categories/<int:category_id>', methods=['DELETE'])
@api_auth_required
def delete_category_v1(category_id: int):
    user = _current_api_user()
    try:
        CategoryTagService.delete_custom_category(user.id, category_id)
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    return jsonify({'success': True})


@api_v1_bp.route('/tags', methods=['GET'])
@api_auth_required
def list_tags_v1():
    return jsonify({'items': CategoryTagService.list_tags(_current_api_user().id)})


@api_v1_bp.route('/tags', methods=['POST'])
@api_auth_required
def create_tag_v1():
    user = _current_api_user()
    payload, err = _parse_body(TagCreateSchema)
    if err:
        return err
    tag = CategoryTagService.create_tag(user.id, payload.name, payload.color)
    return jsonify({'tag': tag.to_dict()}), 201


@api_v1_bp.route('/tags/<int:tag_id>', methods=['DELETE'])
@api_auth_required
def delete_tag_v1(tag_id: int):
    user = _current_api_user()
    try:
        CategoryTagService.delete_tag(user.id, tag_id)
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    return jsonify({'success': True})


# ---------------------------------------------------------------------------
# Recurring Expenses & Savings Goals (/api/v1/recurring, /goals)
# ---------------------------------------------------------------------------

@api_v1_bp.route('/recurring', methods=['GET'])
@api_auth_required
def list_recurring_v1():
    return jsonify({'items': RecurringService.list_for_user(_current_api_user())})


@api_v1_bp.route('/recurring', methods=['POST'])
@api_auth_required
def create_recurring_v1():
    user = _current_api_user()
    payload, err = _parse_body(RecurringCreateSchema)
    if err:
        return err

    item = RecurringService.create_recurring(
        user=user,
        amount=payload.amount,
        currency=payload.currency,
        category=payload.category,
        description=payload.description or '',
        frequency=payload.frequency,
        next_run_date=payload.next_run_date,
        is_active=payload.is_active,
    )
    rates = get_current_rates()
    return jsonify({'recurring': RecurringService.serialize(item, user.currency, rates)}), 201


@api_v1_bp.route('/recurring/<int:recurring_id>', methods=['PUT'])
@api_auth_required
def update_recurring_v1(recurring_id: int):
    user = _current_api_user()
    payload, err = _parse_body(RecurringUpdateSchema)
    if err:
        return err

    try:
        item = RecurringService.update_recurring(
            user=user,
            recurring_id=recurring_id,
            amount=payload.amount,
            currency=payload.currency,
            category=payload.category,
            description=payload.description,
            frequency=payload.frequency,
            next_run_date=payload.next_run_date,
            is_active=payload.is_active,
        )
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    rates = get_current_rates()
    return jsonify({'recurring': RecurringService.serialize(item, user.currency, rates)})


@api_v1_bp.route('/recurring/<int:recurring_id>', methods=['DELETE'])
@api_auth_required
def delete_recurring_v1(recurring_id: int):
    user = _current_api_user()
    try:
        RecurringService.delete_recurring(user, recurring_id)
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    return jsonify({'success': True})


@api_v1_bp.route('/recurring/run-due', methods=['POST'])
@api_auth_required
def run_due_recurring_v1():
    """Manually trigger due recurring expense processing for the authenticated user."""
    user = _current_api_user()
    try:
        raw = extract_json_dict(request)
    except ValueError as exc:
        return _error_response('ValidationError', str(exc), 400)
    as_of_str = raw.get('as_of')
    as_of = None
    if as_of_str:
        try:
            as_of = datetime.strptime(as_of_str, '%Y-%m-%d').date()
        except ValueError:
            return _error_response('ValidationError', 'as_of must be YYYY-MM-DD.', 400)
    created = RecurringService.process_due(as_of=as_of, user_id=user.id)
    return jsonify({'created_count': created})


@api_v1_bp.route('/goals', methods=['GET'])
@api_auth_required
def list_goals_v1():
    return jsonify({'items': GoalService.list_goals(_current_api_user())})


@api_v1_bp.route('/goals', methods=['POST'])
@api_auth_required
def create_goal_v1():
    user = _current_api_user()
    payload, err = _parse_body(SavingsGoalCreateSchema)
    if err:
        return err

    goal = GoalService.create_goal(
        user=user,
        title=payload.title,
        target_amount=payload.target_amount,
        current_amount=payload.current_amount,
        currency=payload.currency,
        target_date=payload.target_date,
        icon=payload.icon,
        color=payload.color,
    )
    rates = get_current_rates()
    return jsonify({'goal': GoalService.serialize(goal, user.currency, rates)}), 201


@api_v1_bp.route('/goals/<int:goal_id>', methods=['PUT'])
@api_auth_required
def update_goal_v1(goal_id: int):
    user = _current_api_user()
    payload, err = _parse_body(SavingsGoalUpdateSchema)
    if err:
        return err

    try:
        goal = GoalService.update_goal(
            user=user,
            goal_id=goal_id,
            title=payload.title,
            target_amount=payload.target_amount,
            currency=payload.currency,
            target_date=payload.target_date,
            icon=payload.icon,
            color=payload.color,
        )
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    rates = get_current_rates()
    return jsonify({'goal': GoalService.serialize(goal, user.currency, rates)})


@api_v1_bp.route('/goals/<int:goal_id>/contribute', methods=['POST'])
@api_auth_required
def contribute_goal_v1(goal_id: int):
    user = _current_api_user()
    payload, err = _parse_body(GoalContributionSchema)
    if err:
        return err

    try:
        goal = GoalService.contribute(user, goal_id, payload.amount, payload.currency)
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    rates = get_current_rates()
    return jsonify({'goal': GoalService.serialize(goal, user.currency, rates)})


@api_v1_bp.route('/goals/<int:goal_id>', methods=['DELETE'])
@api_auth_required
def delete_goal_v1(goal_id: int):
    user = _current_api_user()
    try:
        GoalService.delete_goal(user, goal_id)
    except LookupError as exc:
        return _error_response('NotFound', str(exc), 404)
    return jsonify({'success': True})


# ---------------------------------------------------------------------------
# Dashboard, Reports & Exchange Rates (/api/v1/dashboard, /reports, /rates)
# ---------------------------------------------------------------------------

@api_v1_bp.route('/dashboard/summary', methods=['GET'])
@api_auth_required
def dashboard_summary_v1():
    user = _current_api_user()
    summary = DashboardService.get_dashboard_summary(user)
    rates = get_current_rates()
    recent = [
        ExpenseService.serialize_expense(e, user.currency, rates)
        for e in ExpenseRepository.list_recent_for_user(user.id, limit=6)
    ]
    return jsonify({**summary, 'recent_transactions': recent})


@api_v1_bp.route('/reports/summary', methods=['GET'])
@api_auth_required
def reports_summary_v1():
    return jsonify(DashboardService.get_reports_summary(_current_api_user()))


@api_v1_bp.route('/rates', methods=['GET'])
def rates_v1():
    """Return cached live exchange rates and update timestamp."""
    snap = get_exchange_rates_snapshot()
    return jsonify({
        'base': 'USD',
        'rates': snap['rates'],
        'updated_at': snap['updated_at'],
        'source': snap['source'],
    })
