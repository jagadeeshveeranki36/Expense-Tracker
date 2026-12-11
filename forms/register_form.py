import re

from flask_wtf import FlaskForm
from wtforms import PasswordField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Optional, ValidationError

from models.user import User
from utils.finance import CURRENCY_CHOICES, is_common_password


class RegisterForm(FlaskForm):
    """Registration form for new users."""
    username = StringField('Username', validators=[
        DataRequired(message="Username is required"),
        Length(min=3, max=30, message="Username must be between 3 and 30 characters")
    ])
    email = StringField('Email Address', validators=[
        DataRequired(message="Email is required"),
        Email(message="Please enter a valid email address")
    ])
    bank_name = StringField('Bank / Account Label', default='Primary Bank', validators=[
        Optional(),
        Length(max=100, message="Bank name cannot exceed 100 characters")
    ])
    currency = SelectField('Preferred Currency', choices=CURRENCY_CHOICES, default='INR', validators=[
        Optional()
    ])
    password = PasswordField('Password', validators=[
        DataRequired(message="Password is required"),
        Length(min=10, message="Password must be at least 10 characters long")
    ])
    confirm_password = PasswordField('Confirm Password', validators=[
        DataRequired(message="Please confirm your password"),
        EqualTo('password', message="Passwords do not match")
    ])
    submit = SubmitField('Create Account')

    def validate_password(self, password):
        p = password.data or ''
        if len(p) < 10:
            raise ValidationError("Password must be at least 10 characters long.")
        if is_common_password(p):
            raise ValidationError("Password is too common. Please choose a stronger passphrase.")
        if not re.search(r"[a-z]", p):
            raise ValidationError("Password must contain at least one lowercase letter.")
        if not re.search(r"[A-Z]", p):
            raise ValidationError("Password must contain at least one uppercase letter.")
        if not re.search(r"[0-9]", p):
            raise ValidationError("Password must contain at least one number.")
        if not re.search(r"[!@#$%^&*(),.?\":{}|<>_]", p):
            raise ValidationError("Password must contain at least one special character.")

    def validate_username(self, username):
        user = User.query.filter_by(username=username.data.strip()).first()
        if user:
            raise ValidationError('Username is already taken.')

    def validate_email(self, email):
        user = User.query.filter_by(email=email.data.strip().lower()).first()
        if user:
            raise ValidationError('Email address is already registered.')
