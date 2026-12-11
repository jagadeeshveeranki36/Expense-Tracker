"""Repository for CustomCategories and Tags."""

from typing import Optional

from models import db
from models.category import CustomCategory
from models.tag import Tag


class CategoryTagRepository:
    @staticmethod
    def list_categories(user_id: int) -> list[CustomCategory]:
        return list(
            CustomCategory.query.filter_by(user_id=user_id)
            .order_by(CustomCategory.name.asc())
            .all()
        )

    @staticmethod
    def get_category_for_user(category_id: int, user_id: int) -> Optional[CustomCategory]:
        return CustomCategory.query.filter_by(id=category_id, user_id=user_id).first()

    @staticmethod
    def get_category_by_name(user_id: int, name: str) -> Optional[CustomCategory]:
        return CustomCategory.query.filter_by(user_id=user_id, name=name).first()

    @staticmethod
    def save_category(category: CustomCategory) -> CustomCategory:
        db.session.add(category)
        db.session.commit()
        return category

    @staticmethod
    def delete_category(category: CustomCategory) -> None:
        db.session.delete(category)
        db.session.commit()

    @staticmethod
    def list_tags(user_id: int) -> list[Tag]:
        return list(Tag.query.filter_by(user_id=user_id).order_by(Tag.name.asc()).all())

    @staticmethod
    def get_tag_for_user(tag_id: int, user_id: int) -> Optional[Tag]:
        return Tag.query.filter_by(id=tag_id, user_id=user_id).first()

    @staticmethod
    def get_or_create_tags(user_id: int, names: list[str]) -> list[Tag]:
        tags: list[Tag] = []
        seen: set[str] = set()
        for raw_name in names:
            clean = raw_name.strip()[:40]
            if not clean or clean.lower() in seen:
                continue
            seen.add(clean.lower())
            tag = Tag.query.filter_by(user_id=user_id, name=clean).first()
            if tag is None:
                tag = Tag(user_id=user_id, name=clean)
                db.session.add(tag)
                db.session.flush()
            tags.append(tag)
        return tags

    @staticmethod
    def save_tag(tag: Tag) -> Tag:
        db.session.add(tag)
        db.session.commit()
        return tag

    @staticmethod
    def delete_tag(tag: Tag) -> None:
        db.session.delete(tag)
        db.session.commit()
