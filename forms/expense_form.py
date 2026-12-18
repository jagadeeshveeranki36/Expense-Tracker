from flask_wtf import FlaskForm
from wtforms import DateField, DecimalField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, Length, NumberRange, Optional

from utils.finance import CATEGORY_CHOICES, CURRENCY_CHOICES, local_today


class ExpenseForm(FlaskForm):
    """Form to add or edit an expense record."""
    amount = DecimalField('Amount', validators=[
        DataRequired(message="Amount is required"),
        NumberRange(min=0.01, max=1000000000, message="Amount must be between 0.01 and 1,000,000,000")
    ], places=2)

    currency = SelectField('Currency', choices=CURRENCY_CHOICES, default='INR', validators=[
        DataRequired(message="Currency is required")
    ])

    category = SelectField(
        'Category',
        choices=[('', 'Select category')] + CATEGORY_CHOICES,
        default='',
        validators=[DataRequired(message="Category is required")],
    )

    description = StringField('Description', validators=[
        Optional(),
        Length(max=255, message="Description cannot exceed 255 characters")
    ])

    date = DateField('Date', default=local_today, validators=[
        DataRequired(message="Date is required")
    ])

    submit = SubmitField('Save Expense')
