"""Small set of Windows shell utilities excluded from work app categories."""

from sqlalchemy import func, select

from ppserver.models import AppCategory

UTILITY_APP_NAMES = frozenset(
    {
        "explorer.exe",
        "taskmgr.exe",
        "startmenuexperiencehost.exe",
        "searchhost.exe",
        "searchapp.exe",
        "shellexperiencehost.exe",
        "lockapp.exe",
    }
)


def is_utility_app(app_name: str) -> bool:
    return app_name.casefold() in UTILITY_APP_NAMES


def category_for_activity(org_id, app_name):
    """Resolve the configured category for an application."""
    app_rule = (
        select(AppCategory.category)
        .where(AppCategory.org_id == org_id, AppCategory.app_name == app_name)
        .limit(1)
        .scalar_subquery()
    )
    return func.coalesce(app_rule, "uncategorized")
