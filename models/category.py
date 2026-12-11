from datetime import datetime, timezone

from models import db


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class CustomCategory(db.Model):
    """Per-user custom expense categories with icon and accent color."""
    __tablename__ = 'custom_categories'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'name', name='uq_custom_categories_user_name'),
        db.Index('ix_custom_categories_user_id', 'user_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    name = db.Column(db.String(50), nullable=False)
    icon = db.Column(db.String(50), nullable=False, default='tag')
    color = db.Column(db.String(20), nullable=False, default='#6366f1')
    created_at = db.Column(db.DateTime, default=_utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'icon': self.icon,
            'color': self.color,
            'is_custom': True,
        }
