from datetime import datetime, timezone

from models import db


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Attachment(db.Model):
    """Validated receipt image or PDF attachment associated with an expense."""
    __tablename__ = 'attachments'
    __table_args__ = (
        db.Index('ix_attachments_expense_id', 'expense_id'),
        db.Index('ix_attachments_user_id', 'user_id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    expense_id = db.Column(db.Integer, db.ForeignKey('expenses.id', ondelete='CASCADE'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    stored_filename = db.Column(db.String(256), nullable=False, unique=True)
    original_filename = db.Column(db.String(255), nullable=False)
    content_type = db.Column(db.String(100), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=_utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'expense_id': self.expense_id,
            'original_filename': self.original_filename,
            'content_type': self.content_type,
            'size_bytes': self.size_bytes,
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M:%S') if self.created_at else None,
        }
