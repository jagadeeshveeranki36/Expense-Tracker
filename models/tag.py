from datetime import datetime, timezone

from models import db


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


expense_tags = db.Table(
    'expense_tags',
    db.Column('expense_id', db.Integer, db.ForeignKey('expenses.id', ondelete='CASCADE'), primary_key=True),
    db.Column('tag_id', db.Integer, db.ForeignKey('tags.id', ondelete='CASCADE'), primary_key=True),
)


class Tag(db.Model):
    """User-scoped tags for organizing expenses."""
    __tablename__ = 'tags'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'name', name='uq_tags_user_name'),
        db.Index('ix_tags_user_id', 'user_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    name = db.Column(db.String(40), nullable=False)
    color = db.Column(db.String(20), nullable=False, default='#38bdf8')
    created_at = db.Column(db.DateTime, default=_utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'color': self.color,
        }
