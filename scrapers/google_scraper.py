"""
Google Maps / Google Search Business Data Scraper
Extracts business names, phone numbers, addresses, ratings, and websites.
"""

import re
import time
import random
import logging
from typing import Optional
from urllib.parse import quote_plus

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


class GoogleScraper:
    """Scrape business information from Google Search results."""

    SEARCH_URL = "https://www.google.com/search"

    # Rotate through realistic User-Agent strings
    USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) "
        "Gecko/20100101 Firefox/121.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_2) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/17.2 Safari/605.1.15",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
    ]

    def __init__(self, delay: tuple[float, float] = (2.0, 5.0)):
        """
        Args:
            delay: Min/max seconds to wait between requests (anti-ban).
        """
        self.delay = delay
        self.session = requests.Session()

    # ------------------------------------------------------------------ #
    #  Public API
    # ------------------------------------------------------------------ #

    def search_businesses(
        self,
        query: str,
        location: str = "",
        num_pages: int = 3,
    ) -> list[dict]:
        """
        Search Google for business listings.

        Args:
            query:     e.g. "restaurants", "plumbers", "hotels"
            location:  e.g. "Mumbai", "Delhi", "New York"
            num_pages: How many result pages to scrape (10 results each).

        Returns:
            List of dicts with keys:
                name, phone, address, website, rating, description, source
        """
        full_query = f"{query} {location}".strip()
        logger.info("Google search: %s  (pages=%d)", full_query, num_pages)

        results: list[dict] = []

        for page in range(num_pages):
            start = page * 10
            params = {
                "q": full_query,
                "start": str(start),
                "num": "10",
                "hl": "en",
            }
            html = self._fetch(self.SEARCH_URL, params)
            if html is None:
                logger.warning("Google returned empty for page %d", page)
                continue

            page_results = self._parse_search_results(html)
            results.extend(page_results)
            logger.info("  page %d => %d results", page + 1, len(page_results))

            self._sleep()

        # De-duplicate by name+phone
        results = self._deduplicate(results)
        logger.info("Total unique results: %d", len(results))
        return results

    def search_local(
        self,
        query: str,
        location: str = "",
        num_pages: int = 3,
    ) -> list[dict]:
        """
        Search Google Maps-style local results
        (uses 'near me' pattern for better local pack results).
        """
        map_query = f"{query} near {location}" if location else query
        return self.search_businesses(map_query, "", num_pages)

    # ------------------------------------------------------------------ #
    #  Internal helpers
    # ------------------------------------------------------------------ #

    def _fetch(self, url: str, params: dict | None = None) -> Optional[str]:
        headers = {
            "User-Agent": random.choice(self.USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,application/xml;"
                      "q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
        }
        try:
            resp = self.session.get(
                url, params=params, headers=headers, timeout=15,
            )
            resp.raise_for_status()
            return resp.text
        except requests.RequestException as exc:
            logger.error("Request failed: %s", exc)
            return None

    def _parse_search_results(self, html: str) -> list[dict]:
        soup = BeautifulSoup(html, "html.parser")
        results: list[dict] = []

        # --- Local / Map pack results ---
        for card in soup.select("div.VkpGBb, div.rllt__details"):
            data = self._extract_local_card(card)
            if data:
                results.append(data)

        # --- Regular organic results ---
        for div in soup.select("div.g, div.tF2Cxc"):
            data = self._extract_organic(div)
            if data:
                results.append(data)

        return results

    def _extract_local_card(self, tag) -> Optional[dict]:
        name = self._text(tag.select_one("span.OSrXXb, div.dbg0pd"))
        address = self._text(tag.select_one("span.rllt__details div:nth-of-type(2)"))
        rating = self._text(tag.select_one("span.yi40Hd, span.BTtC6e"))
        phone = self._text(tag.select_one('span[data-dtype="d3ph"]'))

        if not name:
            return None

        return {
            "name": name,
            "phone": phone or self._find_phone_in(tag.get_text(" ")),
            "address": address,
            "website": "",
            "rating": rating,
            "description": "",
            "source": "Google Local",
        }

    def _extract_organic(self, tag) -> Optional[dict]:
        title_el = tag.select_one("h3")
        name = self._text(title_el)
        link_el = tag.select_one("a[href]")
        website = link_el["href"] if link_el else ""
        snippet = self._text(tag.select_one("div.VwiC3b, span.aCOpRe"))

        if not name:
            return None

        full_text = tag.get_text(" ")
        phone = self._find_phone_in(full_text)
        address = self._find_address_in(full_text)

        return {
            "name": name,
            "phone": phone,
            "address": address,
            "website": website,
            "rating": "",
            "description": snippet,
            "source": "Google Search",
        }

    # ------------------------------------------------------------------ #
    #  Text extraction utilities
    # ------------------------------------------------------------------ #

    _PHONE_RE = re.compile(
        r"""
        (?:\+?\d{1,3}[\s.-]?)?   # country code
        (?:\(?\d{2,5}\)?[\s.-]?)  # area code
        \d{3,4}[\s.-]?\d{3,4}    # local number
        """,
        re.VERBOSE,
    )

    _EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")

    def _find_phone_in(self, text: str) -> str:
        m = self._PHONE_RE.search(text)
        return m.group().strip() if m else ""

    def _find_address_in(self, text: str) -> str:
        """Very rough address heuristic – returns the longest comma-separated chunk."""
        chunks = [c.strip() for c in text.split("·")]
        for c in chunks:
            if any(kw in c.lower() for kw in ("road", "street", "nagar", "colony",
                                                "sector", "block", "plot", "lane",
                                                "near", "opp", "floor", "market")):
                return c[:200]
        return ""

    @staticmethod
    def _text(el) -> str:
        return el.get_text(strip=True) if el else ""

    # ------------------------------------------------------------------ #

    def _sleep(self):
        time.sleep(random.uniform(*self.delay))

    @staticmethod
    def _deduplicate(items: list[dict]) -> list[dict]:
        seen: set[str] = set()
        unique: list[dict] = []
        for item in items:
            key = (item.get("name", "").lower() + item.get("phone", "")).strip()
            if key and key not in seen:
                seen.add(key)
                unique.append(item)
        return unique
