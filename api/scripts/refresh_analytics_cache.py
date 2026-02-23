from app.config import get_settings
from app.sql_repository import refresh_analytics_cache


def main() -> None:
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is required in api/.env")
    print("Refreshing caches (search helper + dataset overview + market insights)...")
    refresh_analytics_cache(settings)
    print("Done. Search and analytics caches are up to date.")


if __name__ == "__main__":
    main()
