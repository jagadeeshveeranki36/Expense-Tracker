"""Pydantic validation schemas and request JSON helpers for REST API endpoints."""

import math
from datetime import date
from typing import Any, List, Optional

from flask import Request
from pydantic import BaseModel, EmailStr, Field, field_validator

from utils.finance import FALLBACK_RATES

MAX_FINANCIAL_AMOUNT = 1_000_000_000.0


def extract_json_dict(req: Request) -> dict[str, Any]:
    """Safely extracts a JSON object body; raises ValueError for non-object or malformed JSON."""
    if not req.data or not req.data.strip():
        return {}
    raw = req.get_json(silent=True)
    if raw is None or not isinstance(raw, dict):
        raise ValueError('Request body must be a JSON object.')
    return raw


def _validate_currency_code(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    code = v.strip().upper()
    if code not in FALLBACK_RATES:
        raise ValueError(f"Unsupported currency '{code}'.")
    return code


def _check_finite_amount(v: Optional[float], allow_zero: bool = False) -> Optional[float]:
    if v is None:
        return None
    if not math.isfinite(v):
        raise ValueError('Amount must be a finite number.')
    if allow_zero:
        if v < 0:
            raise ValueError('Amount must not be negative.')
    elif v <= 0:
        raise ValueError('Amount must be greater than zero.')
    if v > MAX_FINANCIAL_AMOUNT:
        raise ValueError(f'Amount exceeds maximum allowed value ({MAX_FINANCIAL_AMOUNT:,.0f}).')
    return v


class RegisterApiSchema(BaseModel):
    username: str = Field(..., min_length=3, max_length=30)
    email: EmailStr
    password: str = Field(..., min_length=10, max_length=128)
    currency: str = Field(default='INR', max_length=10)
    bank_name: Optional[str] = Field(default='Primary Bank', max_length=100)

    @field_validator('currency')
    @classmethod
    def check_currency(cls, v: str) -> str:
        res = _validate_currency_code(v)
        return res or 'INR'


class LoginApiSchema(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class RefreshTokenSchema(BaseModel):
    refresh_token: str = Field(..., min_length=10)


class VerifyEmailSchema(BaseModel):
    token: str = Field(..., min_length=10)


class ForgotPasswordSchema(BaseModel):
    email: EmailStr


class ResetPasswordSchema(BaseModel):
    token: str = Field(..., min_length=10)
    password: str = Field(..., min_length=10, max_length=128)


class ProfileUpdateSchema(BaseModel):
    username: Optional[str] = Field(default=None, min_length=3, max_length=30)
    email: Optional[EmailStr] = None
    currency: Optional[str] = Field(default=None, max_length=10)
    bank_name: Optional[str] = Field(default=None, max_length=100)
    profile_pic: Optional[str] = Field(default=None, max_length=256)
    current_password: Optional[str] = None
    new_password: Optional[str] = Field(default=None, min_length=10, max_length=128)

    @field_validator('currency')
    @classmethod
    def check_currency(cls, v: Optional[str]) -> Optional[str]:
        return _validate_currency_code(v)


class DeleteAccountSchema(BaseModel):
    password: str = Field(..., min_length=1, max_length=128)


class ExpenseCreateSchema(BaseModel):
    amount: float = Field(..., gt=0, le=MAX_FINANCIAL_AMOUNT, allow_inf_nan=False)
    currency: Optional[str] = Field(default=None, max_length=10)
    category: str = Field(..., min_length=1, max_length=50)
    description: Optional[str] = Field(default='', max_length=255)
    date: date
    tags: Optional[List[str]] = Field(default=None)

    @field_validator('amount')
    @classmethod
    def check_amount(cls, v: float) -> float:
        res = _check_finite_amount(v, allow_zero=False)
        assert res is not None
        return res

    @field_validator('currency')
    @classmethod
    def check_currency(cls, v: Optional[str]) -> Optional[str]:
        return _validate_currency_code(v)

    @field_validator('category')
    @classmethod
    def check_category(cls, v: str) -> str:
        cat = v.strip()
        if not cat:
            raise ValueError('Category is required.')
        return cat


class ExpenseUpdateSchema(BaseModel):
    amount: Optional[float] = Field(default=None, gt=0, le=MAX_FINANCIAL_AMOUNT, allow_inf_nan=False)
    currency: Optional[str] = Field(default=None, max_length=10)
    category: Optional[str] = Field(default=None, min_length=1, max_length=50)
    description: Optional[str] = Field(default=None, max_length=255)
    date: Optional[date] = None
    tags: Optional[List[str]] = Field(default=None)

    @field_validator('amount')
    @classmethod
    def check_amount(cls, v: Optional[float]) -> Optional[float]:
        return _check_finite_amount(v, allow_zero=False)

    @field_validator('currency')
    @classmethod
    def check_currency(cls, v: Optional[str]) -> Optional[str]:
        return _validate_currency_code(v)

    @field_validator('category')
    @classmethod
    def check_category(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cat = v.strip()
        if not cat:
            raise ValueError('Category cannot be empty.')
        return cat


class BudgetSetSchema(BaseModel):
    category: str = Field(..., min_length=1, max_length=50)
    limit: float = Field(..., ge=0, le=MAX_FINANCIAL_AMOUNT, allow_inf_nan=False)
    currency: Optional[str] = Field(default=None, max_length=10)
    month: Optional[int] = Field(default=None, ge=1, le=12)
    year: Optional[int] = Field(default=None, ge=2000, le=2100)

    @field_validator('limit')
    @classmethod
    def check_limit(cls, v: float) -> float:
        res = _check_finite_amount(v, allow_zero=True)
        assert res is not None
        return res

    @field_validator('category')
    @classmethod
    def check_category(cls, v: str) -> str:
        cat = v.strip()
        if not cat:
            raise ValueError('Category is required.')
        return cat

    @field_validator('currency')
    @classmethod
    def check_currency(cls, v: Optional[str]) -> Optional[str]:
        return _validate_currency_code(v)


class IncomeCreateSchema(BaseModel):
    amount: float = Field(..., gt=0, le=MAX_FINANCIAL_AMOUNT, allow_inf_nan=False)
    currency: Optional[str] = Field(default=None, max_length=10)
    source: str = Field(default='Salary', min_length=1, max_length=80)
    description: Optional[str] = Field(default='', max_length=255)
    date: date

    @field_validator('amount')
    @classmethod
    def check_amount(cls, v: float) -> float:
        res = _check_finite_amount(v, allow_zero=False)
        assert res is not None
        return res

    @field_validator('currency')
    @classmethod
    def check_currency(cls, v: Optional[str]) -> Optional[str]:
        return _validate_currency_code(v)


class IncomeUpdateSchema(BaseModel):
    amount: Optional[float] = Field(default=None, gt=0, le=MAX_FINANCIAL_AMOUNT, allow_inf_nan=False)
    currency: Optional[str] = Field(default=None, max_length=10)
    source: Optional[str] = Field(default=None, min_length=1, max_length=80)
    description: Optional[str] = Field(default=None, max_length=255)
    date: Optional[date] = None

    @field_validator('amount')
    @classmethod
    def check_amount(cls, v: Optional[float]) -> Optional[float]:
        return _check_finite_amount(v, allow_zero=False)

    @field_validator('currency')
    @classmethod
    def check_currency(cls, v: Optional[str]) -> Optional[str]:
        return _validate_currency_code(v)


class CustomCategorySchema(BaseModel):
    name: str = Field(..., min_length=1, max_length=50)
    icon: str = Field(default='tag', min_length=1, max_length=50)
    color: str = Field(default='#6366f1', min_length=4, max_length=20)


class TagCreateSchema(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)
    color: str = Field(default='#38bdf8', min_length=4, max_length=20)


class RecurringCreateSchema(BaseModel):
    amount: float = Field(..., gt=0, le=MAX_FINANCIAL_AMOUNT, allow_inf_nan=False)
    currency: Optional[str] = Field(default=None, max_length=10)
    category: str = Field(..., min_length=1, max_length=50)
    description: Optional[str] = Field(default='', max_length=255)
    frequency: str = Field(default='monthly')
    next_run_date: date
    is_active: bool = True

    @field_validator('amount')
    @classmethod
    def check_amount(cls, v: float) -> float:
        res = _check_finite_amount(v, allow_zero=False)
        assert res is not None
        return res

    @field_validator('currency')
    @classmethod
    def check_currency(cls, v: Optional[str]) -> Optional[str]:
        return _validate_currency_code(v)

    @field_validator('frequency')
    @classmethod
    def check_frequency(cls, v: str) -> str:
        freq = v.strip().lower()
        if freq not in {'daily', 'weekly', 'monthly'}:
            raise ValueError("Frequency must be 'daily', 'weekly', or 'monthly'.")
        return freq


class RecurringUpdateSchema(BaseModel):
    amount: Optional[float] = Field(default=None, gt=0, le=MAX_FINANCIAL_AMOUNT, allow_inf_nan=False)
    currency: Optional[str] = Field(default=None, max_length=10)
    category: Optional[str] = Field(default=None, min_length=1, max_length=50)
    description: Optional[str] = Field(default=None, max_length=255)
    frequency: Optional[str] = None
    next_run_date: Optional[date] = None
    is_active: Optional[bool] = None

    @field_validator('amount')
    @classmethod
    def check_amount(cls, v: Optional[float]) -> Optional[float]:
        return _check_finite_amount(v, allow_zero=False)

    @field_validator('currency')
    @classmethod
    def check_currency(cls, v: Optional[str]) -> Optional[str]:
        return _validate_currency_code(v)

    @field_validator('frequency')
    @classmethod
    def check_frequency(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        freq = v.strip().lower()
        if freq not in {'daily', 'weekly', 'monthly'}:
            raise ValueError("Frequency must be 'daily', 'weekly', or 'monthly'.")
        return freq


class SavingsGoalCreateSchema(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)
    target_amount: float = Field(..., gt=0, le=MAX_FINANCIAL_AMOUNT, allow_inf_nan=False)
    current_amount: float = Field(default=0.0, ge=0, le=MAX_FINANCIAL_AMOUNT, allow_inf_nan=False)
    currency: Optional[str] = Field(default=None, max_length=10)
    target_date: Optional[date] = None
    icon: str = Field(default='target', max_length=50)
    color: str = Field(default='#10b981', max_length=20)

    @field_validator('target_amount')
    @classmethod
    def check_target(cls, v: float) -> float:
        res = _check_finite_amount(v, allow_zero=False)
        assert res is not None
        return res

    @field_validator('current_amount')
    @classmethod
    def check_current(cls, v: float) -> float:
        res = _check_finite_amount(v, allow_zero=True)
        assert res is not None
        return res

    @field_validator('currency')
    @classmethod
    def check_currency(cls, v: Optional[str]) -> Optional[str]:
        return _validate_currency_code(v)


class SavingsGoalUpdateSchema(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=100)
    target_amount: Optional[float] = Field(default=None, gt=0, le=MAX_FINANCIAL_AMOUNT, allow_inf_nan=False)
    currency: Optional[str] = Field(default=None, max_length=10)
    target_date: Optional[date] = None
    icon: Optional[str] = Field(default=None, max_length=50)
    color: Optional[str] = Field(default=None, max_length=20)

    @field_validator('target_amount')
    @classmethod
    def check_target(cls, v: Optional[float]) -> Optional[float]:
        return _check_finite_amount(v, allow_zero=False)

    @field_validator('currency')
    @classmethod
    def check_currency(cls, v: Optional[str]) -> Optional[str]:
        return _validate_currency_code(v)


class GoalContributionSchema(BaseModel):
    amount: float = Field(..., gt=0, le=MAX_FINANCIAL_AMOUNT, allow_inf_nan=False)
    currency: Optional[str] = Field(default=None, max_length=10)

    @field_validator('amount')
    @classmethod
    def check_amount(cls, v: float) -> float:
        res = _check_finite_amount(v, allow_zero=False)
        assert res is not None
        return res

    @field_validator('currency')
    @classmethod
    def check_currency(cls, v: Optional[str]) -> Optional[str]:
        return _validate_currency_code(v)
