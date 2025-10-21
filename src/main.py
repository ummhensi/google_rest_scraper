import asyncio
import os
from dotenv import load_dotenv

from src.orchestrator import run_scrape
from src import config


def main() -> None:
    load_dotenv()
    api_key = os.getenv("GOOGLE_MAPS_API_KEY")
    if not api_key:
        raise RuntimeError("GOOGLE_MAPS_API_KEY is not set. Export it or create a .env file.")

    asyncio.run(
        run_scrape(
            api_key=api_key,
            cities=config.CITIES,
            category_queries=config.CATEGORY_QUERIES,
            search_radius_m=config.SEARCH_RADIUS_METERS,
            per_query_page_limit=config.PER_QUERY_PAGE_LIMIT,
            website_max_concurrency=config.WEBSITE_MAX_CONCURRENCY,
            target_max_rows=config.TARGET_MAX_ROWS,
        )
    )


if __name__ == "__main__":
    main()
