from flask import Blueprint
from flask_login import login_required

from utils.spa import render_spa_or_template

report_bp = Blueprint('report', __name__)


@report_bp.route('/')
@login_required
def index():
    """Renders the dynamic analytics and charts page."""
    return render_spa_or_template('reports.html')
