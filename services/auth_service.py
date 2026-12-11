"""Authentication, account lifecycle, verification, password reset, and GDPR deletion service."""

import os
from datetime import datetime, timezone
from typing import Optional

from flask import current_app

from models.user import User
from repositories.expense_repository import ExpenseRepository
from repositories.user_repository import UserRepository
from services.audit_service import AuditService
from services.mail_service import send_password_reset_email, send_verification_email
from utils.cache import invalidate_user_cache
from utils.finance import get_current_rates
from utils.jwt_auth import generate_signed_token, verify_signed_token
from utils.security import validate_password_complexity


class AuthService:
    @staticmethod
    def register_user(
        username: str,
        email: str,
        password: str,
        currency: str = 'INR',
        bank_name: str = 'Primary Bank',
        send_mail: bool = True,
    ) -> tuple[User, str]:
        clean_username = username.strip()
        clean_email = email.strip().lower()

        if UserRepository.get_by_username(clean_username):
            raise ValueError('That username is already taken.')
        if UserRepository.get_by_email(clean_email):
            raise ValueError('An account with this email already exists.')

        pw_err = validate_password_complexity(password)
        if pw_err:
            raise ValueError(pw_err)

        rates = get_current_rates()
        cur = (currency or 'INR').strip().upper()
        if cur not in rates:
            cur = 'INR'

        user = User(
            username=clean_username,
            email=clean_email,
            bank_name=(bank_name or '').strip()[:100] or 'Primary Bank',
            currency=cur,
            email_verified=False,
        )
        user.set_password(password)
        pic_id = (UserRepository.count_all() % 6) + 1
        user.profile_pic = f'avatar-{pic_id}.svg'

        saved = UserRepository.save(user)
        token = generate_signed_token('verify-email', saved.id, saved.email)
        AuditService.log_event('user_registered', user_id=saved.id, details={'email': saved.email})

        if send_mail:
            send_verification_email(saved.email, saved.username, token)

        return saved, token

    @staticmethod
    def verify_email_token(token: str) -> User:
        data, err = verify_signed_token('verify-email', token, max_age=86400)
        if err or not data:
            raise ValueError(err or 'Invalid verification token.')
        user = UserRepository.get_by_id(int(data['uid']))
        if not user or user.email != data.get('email'):
            raise ValueError('Account not found for verification token.')
        user.email_verified = True
        user.email_verified_at = datetime.now(timezone.utc).replace(tzinfo=None)
        saved = UserRepository.save(user)
        AuditService.log_event('email_verified', user_id=saved.id)
        return saved

    @staticmethod
    def request_password_reset(email: str, send_mail: bool = True) -> Optional[str]:
        user = UserRepository.get_by_email(email)
        if not user:
            return None
        token = generate_signed_token('reset-password', user.id, user.email)
        AuditService.log_event('password_reset_requested', user_id=user.id)
        if send_mail:
            send_password_reset_email(user.email, user.username, token)
        return token

    @staticmethod
    def confirm_password_reset(token: str, new_password: str) -> User:
        data, err = verify_signed_token('reset-password', token, max_age=3600)
        if err or not data:
            raise ValueError(err or 'Invalid or expired reset token.')
        pw_err = validate_password_complexity(new_password)
        if pw_err:
            raise ValueError(pw_err)
        user = UserRepository.get_by_id(int(data['uid']))
        if not user or user.email != data.get('email'):
            raise ValueError('Account not found for reset token.')
        user.set_password(new_password)
        saved = UserRepository.save(user)
        AuditService.log_event('password_reset_completed', user_id=saved.id)
        return saved

    @staticmethod
    def delete_user_account(user: User, password: str) -> None:
        if not user.check_password(password):
            raise ValueError('Incorrect password. Account deletion cancelled.')

        user_id = user.id
        email = user.email

        # Remove uploaded receipts and custom uploaded avatar from disk safely
        receipt_dir = current_app.config.get('RECEIPT_UPLOAD_DIR', '')
        for exp in ExpenseRepository.list_all_for_user(user_id):
            for att in list(exp.attachments or []):
                if receipt_dir and att.stored_filename:
                    p = os.path.join(receipt_dir, os.path.basename(att.stored_filename))
                    if os.path.isfile(p):
                        os.remove(p)

        if user.profile_pic and user.profile_pic.startswith('uploads/avatars/'):
            avatar_dir = current_app.config.get('AVATAR_UPLOAD_DIR', '')
            if avatar_dir:
                p = os.path.join(avatar_dir, os.path.basename(user.profile_pic))
                if os.path.isfile(p):
                    os.remove(p)

        AuditService.log_event('account_deleted', user_id=user_id, details={'email': email})
        invalidate_user_cache(user_id)
        UserRepository.delete(user)
