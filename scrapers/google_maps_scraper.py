"""
Google Maps / Google Local Business Data Scraper
=================================================
Uses Google Local Search (tbm=lcl) to extract structured business data:
  - Name, Rating, Rating Count, Address, Category, Price Range
  - Google Maps link, Service options (dine-in, delivery, etc.)
  - Pagination: 20 results per page via start= offset

Phone numbers are NOT available in Google Local listing pages (requires
JavaScript rendering).  Use JustDial scraper for phone numbers.
"""

import re
import time
import random
import logging
from typing import Optional
from urllib.parse import quote_plus, urlencode

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


class GoogleMapsScraper:
    """Scrape business information from Google Local Search results."""

    BASE_URL = "https://www.google.com/search"
    RESULTS_PER_PAGE = 20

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

    MAX_RETRIES = 3          # retries per page on 429
    BACKOFF_BASE = 60          # seconds base wait on rate-limit (60s per attempt)

    def __init__(self, delay: tuple[float, float] = (3.0, 6.0)):
        self.delay = delay
        self.session = requests.Session()
        # Pick ONE User-Agent for the whole session (consistency avoids detection)
        self._ua = random.choice(self.USER_AGENTS)
        self._rate_limited = False

    # ================================================================== #
    #  Public API
    # ================================================================== #

    def search_businesses(
        self,
        query: str,
        location: str = "",
        num_pages: int = 5,
    ) -> list[dict]:
        """
        Search Google Local for business listings.

        Args:
            query:     e.g. "restaurants", "plumbers", "hotels"
            location:  e.g. "Mumbai", "Delhi", "Surat"
            num_pages: How many pages to scrape (20 results each).

        Returns:
            List of dicts with keys:
                name, rating, rating_count, address, category,
                price_range, services, google_maps_url, source
        """
        search_term = f"{query} in {location}" if location else query
        logger.info(
            "Google Maps search: '%s'  (pages=%d, %d/page)",
            search_term, num_pages, self.RESULTS_PER_PAGE,
        )

        # Warm up: visit Google homepage to get cookies first
        self._warmup()

        all_results: list[dict] = []
        seen_names: set[str] = set()
        empty_pages = 0

        for page in range(num_pages):
            offset = page * self.RESULTS_PER_PAGE
            params = {
                "q": search_term,
                "tbm": "lcl",           # Google Local Search
                "num": str(self.RESULTS_PER_PAGE),
                "start": str(offset),
                "hl": "en",
            }

            html = self._fetch_with_retry(params, page + 1)
            if html is None:
                logger.warning("  page %d: no response", page + 1)
                if self._rate_limited:
                    logger.warning(
                        "  Google is rate-limiting your IP. Wait 15-30 minutes "
                        "and try again, or use JustDial source instead."
                    )
                    print(
                        "\n  ⚠ Google blocked your IP (too many requests).\n"
                        "  Wait 15-30 minutes before trying Google Maps again.\n"
                        "  Tip: Use  -s justdial  for now — it still works!\n"
                    )
                    break
                empty_pages += 1
                if empty_pages >= 2:
                    logger.info("  Stopping: %d consecutive empty pages", empty_pages)
                    break
                self._sleep()
                continue

            page_results = self._parse_local_cards(html)

            # Deduplicate within this run
            new_results = []
            for r in page_results:
                key = r["name"].lower().strip()
                if key and key not in seen_names:
                    seen_names.add(key)
                    new_results.append(r)

            all_results.extend(new_results)
            logger.info(
                "  page %d: %d cards, %d new  (total: %d)",
                page + 1, len(page_results), len(new_results), len(all_results),
            )

            if len(page_results) == 0:
                empty_pages += 1
                if empty_pages >= 2:
                    logger.info("  Stopping: no more results")
                    break
            else:
                empty_pages = 0

            if page < num_pages - 1:
                self._sleep()

        logger.info("Google Maps total: %d unique results", len(all_results))
        return all_results

    # ================================================================== #
    #  HTTP
    # ================================================================== #

    def _fetch_with_retry(self, params: dict, page_num: int) -> Optional[str]:
        """Fetch with automatic retry on 429 rate-limit."""
        for attempt in range(1, self.MAX_RETRIES + 1):
            html = self._fetch(params)
            if html is not None:
                self._rate_limited = False
                return html

            if not self._rate_limited:
                # Non-429 failure, don't retry
                return None

            # 429 rate-limited → backoff and retry
            wait = self.BACKOFF_BASE * attempt + random.uniform(5, 15)
            logger.warning(
                "  Rate-limited (attempt %d/%d). Waiting %.0fs before retry...",
                attempt, self.MAX_RETRIES, wait,
            )
            time.sleep(wait)

            # Reset session (new cookies) and pick a new User-Agent
            self._reset_session()

        logger.error("  Page %d: all %d retries failed.", page_num, self.MAX_RETRIES)
        return None

    def _fetch(self, params: dict) -> Optional[str]:
        """Fetch a Google Local Search page."""
        headers = {
            "User-Agent": self._ua,
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;"
                "q=0.9,image/webp,*/*;q=0.8"
            ),
            "Accept-Language": "en-US,en;q=0.9",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
        }
        try:
            resp = self.session.get(
                self.BASE_URL,
                params=params,
                headers=headers,
                timeout=15,
            )
            # Detect Google rate-limit (429 or redirect to /sorry/)
            if resp.status_code == 429 or "/sorry/" in resp.url:
                self._rate_limited = True
                logger.warning("Google rate-limit detected (429 / CAPTCHA).")
                return None
            resp.raise_for_status()
            return resp.text
        except requests.exceptions.HTTPError as exc:
            if hasattr(exc, 'response') and exc.response is not None:
                if exc.response.status_code == 429 or "/sorry/" in exc.response.url:
                    self._rate_limited = True
                    logger.warning("Google rate-limit detected (429).")
                    return None
            logger.error("Request failed: %s", exc)
            return None
        except requests.RequestException as exc:
            logger.error("Request failed: %s", exc)
            return None

    def _reset_session(self):
        """Create a fresh session with new cookies and User-Agent."""
        self.session.close()
        self.session = requests.Session()
        self._ua = random.choice(self.USER_AGENTS)
        logger.info("  Session reset (new cookies + User-Agent).")
        self._warmup()

    def _warmup(self):
        """Visit Google homepage to establish cookies like a normal browser."""
        try:
            self.session.get(
                "https://www.google.com/",
                headers={
                    "User-Agent": self._ua,
                    "Accept": "text/html,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                },
                timeout=10,
            )
            logger.debug("  Warmup: visited google.com (%d cookies)", len(self.session.cookies))
        except requests.RequestException:
            pass  # non-critical

    # ================================================================== #
    #  Parsing
    # ================================================================== #

    def _parse_local_cards(self, html: str) -> list[dict]:
        """
        Parse Google Local Search HTML and extract business cards.

        Each card is a `div.VkpGBb` element containing:
          - span.OSrXXb          → business name
          - span.yi40Hd          → rating value (e.g. "4.4")
          - span.RDApEe          → rating count (e.g. "(1.1K)")
          - div.rllt__details    → detail lines (category, price, address)
          - div.pJ3Ci            → service options
          - a[data-cid]          → Google place CID
        """
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select("div.VkpGBb")
        results: list[dict] = []

        for card in cards:
            record = self._extract_card(card)
            if record:
                results.append(record)

        return results

    def _extract_card(self, card) -> Optional[dict]:
        """Extract structured data from a single business card."""

        # --- Name ---
        name_el = card.select_one("span.OSrXXb")
        name = self._text(name_el)
        if not name:
            return None

        # Skip junk entries
        if self._is_junk(name):
            return None

        # --- Rating ---
        rating_el = card.select_one("span.yi40Hd")
        rating = self._text(rating_el)

        # --- Rating count ---
        count_el = card.select_one("span.RDApEe")
        rating_count = self._text(count_el)
        # Clean: "(1.1K)" → "1.1K"
        rating_count = rating_count.strip("() ")

        # --- Detail lines (inside div.rllt__details) ---
        # div[0] = name (class dbg0pd)
        # div[1] = "4.4 (1.1K) · ₹400–600 · Punjabi"  (rating + price + category)
        # div[2] = address
        # div[3] = services (class pJ3Ci)
        detail_divs = card.select("div.rllt__details > div")

        category = ""
        price_range = ""
        address = ""

        if len(detail_divs) >= 2:
            info_text = detail_divs[1].get_text(" ", strip=True)
            category, price_range = self._parse_info_line(info_text)

        if len(detail_divs) >= 3:
            address = detail_divs[2].get_text(strip=True)

        # --- Services (dine-in, delivery, etc.) ---
        service_el = card.select_one("div.pJ3Ci")
        services = self._text(service_el)

        # --- Google Maps URL via data-cid ---
        cid_el = card.select_one("a[data-cid]")
        cid = cid_el.get("data-cid", "") if cid_el else ""
        google_maps_url = f"https://www.google.com/maps?cid={cid}" if cid else ""

        # --- Phone (look for tel: links or phone patterns) ---
        phone = ""
        tel_el = card.select_one("a[href^='tel:']")
        if tel_el:
            phone = tel_el.get("href", "").replace("tel:", "").strip()
        else:
            # Try finding a phone pattern in the card text
            phone = self._find_phone(card.get_text(" "))

        # --- Website ---
        website = ""
        for a in card.select("a[href]"):
            href = a.get("href", "")
            if href.startswith("http") and "google.com" not in href:
                website = href
                break

        return {
            "name": name,
            "phone": phone,
            "rating": rating,
            "rating_count": rating_count,
            "address": address,
            "category": category,
            "price_range": price_range,
            "services": services,
            "website": website,
            "google_maps_url": google_maps_url,
            "source": "Google Maps",
        }

    # ================================================================== #
    #  Helpers
    # ================================================================== #

    @staticmethod
    def _text(el) -> str:
        return el.get_text(strip=True) if el else ""

    @staticmethod
    def _parse_info_line(text: str) -> tuple[str, str]:
        """
        Parse the info line to extract category and price range.
        The line may include the rating prefix which we must strip:
          "4.4 (1.1K) · ₹400–600 · Punjabi" → ("Punjabi", "₹400–600")
          "4.3 (189) · Restaurant"            → ("Restaurant", "")
          "$$$ · Italian"                     → ("Italian", "$$$")
        """
        price = ""
        category = ""

        # Split by '·' (middle dot)
        parts = re.split(r"\s*[·•]\s*", text)

        for part in parts:
            part = part.strip()
            if not part:
                continue

            # Skip the rating part (e.g. "4.4 (1.1K)" or "4.7 (489)")
            if re.match(r"^\d\.\d\s*\([\d.,KkMm]+\)$", part):
                continue

            # Detect price indicators
            if re.search(r"[₹$€£]|^\$+$", part):
                price = part
            else:
                if category:
                    category += ", " + part
                else:
                    category = part

        return category, price

    _PHONE_RE = re.compile(
        r"(?:\+?\d{1,3}[\s.-]?)?"
        r"(?:\(?\d{2,5}\)?[\s.-]?)"
        r"\d{3,4}[\s.-]?\d{3,4}",
    )

    def _find_phone(self, text: str) -> str:
        """Try to find a phone number pattern in text."""
        m = self._PHONE_RE.search(text)
        if m:
            candidate = m.group().strip()
            # Filter out things like year numbers or random digits
            digits = re.sub(r"\D", "", candidate)
            if len(digits) >= 10:
                return candidate
        return ""

    _JUNK_PATTERNS = re.compile(
        r"^(restaurants?\s+in|hotels?\s+in|google\.com|sponsored|ad\b)",
        re.IGNORECASE,
    )

    @classmethod
    def _is_junk(cls, name: str) -> bool:
        """Filter out non-business entries."""
        if cls._JUNK_PATTERNS.search(name):
            return True
        if len(name) < 2:
            return True
        return False

    def _sleep(self):
        """Anti-ban delay between requests."""
        delay = random.uniform(*self.delay)
        logger.debug("  Sleeping %.1fs...", delay)
        time.sleep(delay)
