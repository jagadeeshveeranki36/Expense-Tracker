"""Service managing built-in + per-user custom categories and tags."""

from typing import Any

from models.category import CustomCategory
from models.tag import Tag
from repositories.category_tag_repository import CategoryTagRepository
from utils.cache import invalidate_user_cache
from utils.finance import CATEGORIES, VALID_CATEGORIES

_CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ('Food', ('food', 'grocer', 'dining', 'restaurant', 'cafe', 'coffee', 'lunch', 'dinner', 'breakfast', 'snack', 'meal', 'bakery')),
    ('Travel', ('travel', 'transport', 'transit', 'flight', 'train', 'metro', 'taxi', 'cab', 'uber', 'ola', 'bus', 'fuel', 'petrol', 'diesel', 'parking', 'toll', 'hotel')),
    ('Bills', ('bill', 'utilit', 'rent', 'housing', 'electric', 'water', 'internet', 'wifi', 'broadband', 'phone', 'mobile', 'recharge', 'subscription', 'insurance', 'tax')),
    ('Shopping', ('shop', 'retail', 'apparel', 'cloth', 'amazon', 'flipkart', 'store', 'mall', 'electronics', 'gift')),
    ('Entertainment', ('entertain', 'movie', 'cinema', 'music', 'concert', 'netflix', 'spotify', 'game', 'gaming', 'streaming')),
    ('Healthcare', ('health', 'medic', 'doctor', 'pharmacy', 'hospital', 'clinic', 'dental', 'optical', 'wellness')),
    ('Education', ('educat', 'tuition', 'school', 'college', 'course', 'book', 'learning', 'udemy', 'coursera', 'exam')),
)


class CategoryTagService:
    @staticmethod
    def get_all_categories_for_user(user_id: int) -> list[dict[str, Any]]:
        merged = [
            {
                'id': None,
                'name': c['name'],
                'icon': c['icon'],
                'color': c['color'],
                'is_custom': False,
            }
            for c in CATEGORIES
        ]
        for custom in CategoryTagRepository.list_categories(user_id):
            if custom.name in VALID_CATEGORIES:
                continue
            merged.append(custom.to_dict())
        return merged

    @staticmethod
    def resolve_valid_category(user_id: int, raw_category: str) -> str:
        clean = (raw_category or '').strip()
        if not clean:
            return 'Others'
        if clean in VALID_CATEGORIES:
            return clean
        low = clean.lower()
        for valid_cat in VALID_CATEGORIES:
            if valid_cat.lower() == low:
                return valid_cat
        if CategoryTagRepository.get_category_by_name(user_id, clean) is not None:
            return clean
        for canonical, keywords in _CATEGORY_KEYWORDS:
            if any(kw in low for kw in keywords):
                return canonical
        return 'Others'

    @staticmethod
    def create_custom_category(user_id: int, name: str, icon: str = 'tag', color: str = '#6366f1') -> CustomCategory:
        clean_name = name.strip()[:50]
        if not clean_name:
            raise ValueError('Category name is required.')
        if clean_name in VALID_CATEGORIES or CategoryTagRepository.get_category_by_name(user_id, clean_name):
            raise ValueError(f"Category '{clean_name}' already exists.")
        cat = CustomCategory(
            user_id=user_id,
            name=clean_name,
            icon=icon.strip()[:50] or 'tag',
            color=color.strip()[:20] or '#6366f1',
        )
        saved = CategoryTagRepository.save_category(cat)
        invalidate_user_cache(user_id)
        return saved

    @staticmethod
    def update_custom_category(user_id: int, category_id: int, name: str, icon: str, color: str) -> CustomCategory:
        cat = CategoryTagRepository.get_category_for_user(category_id, user_id)
        if not cat:
            raise LookupError('Category not found.')
        clean_name = name.strip()[:50]
        if clean_name in VALID_CATEGORIES:
            raise ValueError('Cannot rename custom category to a built-in category name.')
        dup = CategoryTagRepository.get_category_by_name(user_id, clean_name)
        if dup and dup.id != cat.id:
            raise ValueError(f"Category '{clean_name}' already exists.")
        cat.name = clean_name
        cat.icon = icon.strip()[:50] or cat.icon
        cat.color = color.strip()[:20] or cat.color
        saved = CategoryTagRepository.save_category(cat)
        invalidate_user_cache(user_id)
        return saved

    @staticmethod
    def delete_custom_category(user_id: int, category_id: int) -> None:
        cat = CategoryTagRepository.get_category_for_user(category_id, user_id)
        if not cat:
            raise LookupError('Category not found.')
        CategoryTagRepository.delete_category(cat)
        invalidate_user_cache(user_id)

    @staticmethod
    def list_tags(user_id: int) -> list[dict[str, Any]]:
        return [t.to_dict() for t in CategoryTagRepository.list_tags(user_id)]

    @staticmethod
    def create_tag(user_id: int, name: str, color: str = '#38bdf8') -> Tag:
        clean = name.strip()[:40]
        if not clean:
            raise ValueError('Tag name is required.')
        existing = [t for t in CategoryTagRepository.list_tags(user_id) if t.name.lower() == clean.lower()]
        if existing:
            return existing[0]
        tag = Tag(user_id=user_id, name=clean, color=color.strip()[:20] or '#38bdf8')
        saved = CategoryTagRepository.save_tag(tag)
        invalidate_user_cache(user_id)
        return saved

    @staticmethod
    def delete_tag(user_id: int, tag_id: int) -> None:
        tag = CategoryTagRepository.get_tag_for_user(tag_id, user_id)
        if not tag:
            raise LookupError('Tag not found.')
        CategoryTagRepository.delete_tag(tag)
        invalidate_user_cache(user_id)
