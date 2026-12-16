from flask_wtf import FlaskForm
from wtforms import PasswordField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Optional, ValidationError

from models.user import User
from utils.finance import CURRENCY_CHOICES
from utils.security import validate_password_complexity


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
        err = validate_password_complexity(password.data or '')
        if err:
            raise ValidationError(err)

    def validate_username(self, username):
        user = User.query.filter_by(username=username.data.strip()).first()
        if user:
            raise ValidationError('Username is already taken.')

    def validate_email(self, email):
        user = User.query.filter_by(email=email.data.strip().lower()).first()
        if user:
            raise ValidationError('Email address is already registered.')
