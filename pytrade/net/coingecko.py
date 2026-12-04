import logging
import math
import re
from collections.abc import Collection
from time import sleep

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

BASE_URL = "https://www.coingecko.com/en/categories"


def get_category_num_coins(driver) -> dict[str, int]:
    """Scrape CoinGecko categories pages and return a dict of category_id -> num_coins."""
    results = {}
    page = 1
    while True:
        logger.info(f"Getting categories page: {page}")
        driver.get(f"{BASE_URL}?page={page}")
        soup = BeautifulSoup(driver.get_page_source(), "html.parser")
        rows = soup.select("tbody tr")
        if not rows:
            break
        for row in rows:
            category_link = row.select_one('a[href^="/en/categories/"]')
            if not category_link:
                continue
            m = re.search(r"/en/categories/([^/]+)", category_link["href"])
            if not m:
                continue
            cells = row.find_all("td")
            results[m.group(1)] = int(cells[9].text)
        page += 1
        sleep(2)
    return results


def get_category_coins(driver, category_ids: Collection[str]) -> dict[str, list[str]]:
    """Scrape CoinGecko category pages and return a dict of category_id -> list of coin names."""
    results = {}
    for category in category_ids:
        logger.info(f"Getting coins for: {category}")
        coins = []
        try:
            page = 1
            while True:
                driver.get(f"{BASE_URL}/{category}?page={page}&items=300")
                sleep(1)
                soup = BeautifulSoup(driver.get_page_source(), "html.parser")
                table = soup.select_one('table[data-coin-table-target="table"]')
                if not table:
                    break
                rows = table.select("tbody tr")
                if not rows:
                    break
                coins.extend(
                    row.select_one("td a div div div").text.strip() for row in rows
                )
                if len(rows) < 300:
                    break
                page += 1
        except Exception:
            logger.exception(f"Failed to get coins for category: {category}")
        results[category] = coins
    return results