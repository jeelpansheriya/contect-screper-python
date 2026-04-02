"""
JustDial Business Data Scraper (v3 — production)
=================================================
Extracts: name, phone, rating, rating_count, address, area, city,
          timing, category, pincode, website, and more.

Works by parsing the __NEXT_DATA__ JSON that JustDial embeds in its
server-rendered HTML.  The JSON uses a columnar format:
    columns = [field_names...]
    data    = [[row1_values...], [row2_values...], ...]

Auto-paginates through all available pages to grab maximum results.
"""

import json
import re
import time
import random
import logging
from typing import Optional

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


class JustDialScraper:
    """Scrape business information from JustDial."""

    BASE_URL = "https://www.justdial.com"

    USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) "
        "Gecko/20100101 Firefox/123.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_3) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/17.3 Safari/605.1.15",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36 Edg/122.0.0.0",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    ]

    # Map of JustDial column names to our output field names
    _COLUMN_MAP = {
        "name": "name",
        "nameln": "name",
        "VNumber": "phone",
        "wpnumber": "whatsapp",
        "compRating": "rating",
        "compRatingln": "rating",
        "totalReviews": "rating_count",
        "totJdReviews": "rating_count_num",
        "NewAddress": "address",
        "NewAddressln": "address",
        "area": "area",
        "arealn": "area",
        "city": "city",
        "loccity": "city",
        "pincode": "pincode",
        "type": "category",
        "opstring": "timing_raw",
        "weburl": "jd_url",
        "sharedt_url": "share_url",
        "thumbnail": "image",
        "lat": "latitude",
        "lon": "longitude",
        "vertical_name": "vertical",
        "opennow": "is_open",
        "verified": "verified",
    }

    def __init__(self, delay: tuple[float, float] = (2.0, 4.0)):
        self.delay = delay
        self.session = requests.Session()
        self._warmup()

    # ------------------------------------------------------------------ #
    #  Public API
    # ------------------------------------------------------------------ #

    def search_businesses(
        self,
        query: str,
        city: str = "Delhi",
        num_pages: int = 10,
    ) -> list[dict]:
        """
        Search JustDial and grab ALL listing data.

        Args:
            query:     e.g. "restaurants", "plumbers", "hotels"
            city:      e.g. "Mumbai", "Delhi", "Surat", "Anand"
            num_pages: Max pages to scrape (~10 results per page).
                       Set high to grab everything.

        Returns:
            List of dicts with: name, phone, rating, rating_count,
            address, area, city, pincode, timing, category, website, source
        """
        city_slug = self._slugify_city(city)
        query_slug = query.strip().replace(" ", "-")
        logger.info("JustDial: '%s' in '%s' (max %d pages)", query, city, num_pages)

        all_results: list[dict] = []
        consecutive_empty = 0
        seen_docids: set[str] = set()
        base_url: str = ""  # Will be set after first page redirect

        for page in range(1, num_pages + 1):
            if page == 1:
                url = f"{self.BASE_URL}/{city_slug}/{query_slug}"
            elif base_url:
                # Use the redirected URL (with nct ID) for proper pagination
                url = f"{base_url}/page-{page}"
            else:
                url = f"{self.BASE_URL}/{city_slug}/{query_slug}/page-{page}"

            logger.info("  Fetching page %d ...", page)
            html, final_url = self._fetch(url)

            # Capture the base URL from page 1 redirect
            if page == 1 and final_url:
                # Remove any /page-N suffix from the redirected URL
                base_url = re.sub(r'/page-\d+$', '', final_url)
                logger.info("  Base URL: %s", base_url)

            if html is None:
                consecutive_empty += 1
                if consecutive_empty >= 3:
                    logger.info("  3 consecutive failures — stopping.")
                    break
                continue

            page_results = self._extract_listings(html, seen_docids)

            if page_results:
                consecutive_empty = 0
                all_results.extend(page_results)
                logger.info("  page %d => %d new results (total: %d)",
                            page, len(page_results), len(all_results))
            else:
                consecutive_empty += 1
                logger.info("  page %d => 0 new results", page)
                if consecutive_empty >= 2:
                    logger.info("  No more new results — stopping.")
                    break

            self._sleep()

        logger.info("Total JustDial results: %d", len(all_results))
        return all_results

    # ------------------------------------------------------------------ #
    #  Extraction from __NEXT_DATA__
    # ------------------------------------------------------------------ #

    def _extract_listings(self, html: str, seen_docids: set[str]) -> list[dict]:
        """Extract listing data from the page HTML."""

        # Try __NEXT_DATA__ first (most reliable)
        results = self._extract_from_next_data(html, seen_docids)

        # Fallback: JSON-LD structured data
        if not results:
            results = self._extract_json_ld(html)

        return results

    def _extract_from_next_data(self, html: str, seen_docids: set[str]) -> list[dict]:
        """Parse the __NEXT_DATA__ JSON embedded in the page."""
        m = re.search(
            r'<script\s+id="__NEXT_DATA__"\s+type="application/json">\s*({.+?})\s*</script>',
            html, re.DOTALL,
        )
        if not m:
            return []

        try:
            payload = json.loads(m.group(1))
        except json.JSONDecodeError:
            return []

        # Navigate to listData.results
        try:
            results_obj = payload["props"]["pageProps"]["listData"]["results"]
            columns = results_obj["columns"]   # list of field names
            data_rows = results_obj["data"]     # list of lists (values)
        except (KeyError, TypeError):
            logger.debug("  Could not find listData.results in __NEXT_DATA__")
            return []

        # Build column-index lookup
        col_idx: dict[str, int] = {col: i for i, col in enumerate(columns)}

        results: list[dict] = []
        for row in data_rows:
            if not isinstance(row, list):
                continue

            record = self._row_to_record(row, col_idx)
            if not record:
                continue

            # Skip duplicates (JustDial sometimes repeats across pages)
            docid = record.get("_docid", "")
            if docid and docid in seen_docids:
                continue
            if docid:
                seen_docids.add(docid)

            results.append(record)

        return results

    def _row_to_record(self, row: list, col_idx: dict[str, int]) -> Optional[dict]:
        """Convert a raw data row to a clean dict."""

        def get(col_name: str, default: str = "") -> str:
            idx = col_idx.get(col_name)
            if idx is not None and idx < len(row):
                val = row[idx]
                if val is None:
                    return default
                if isinstance(val, (dict, list)):
                    return val  # handle complex types below
                return str(val).strip()
            return default

        name = get("name") or get("nameln")
        if not name:
            return None

        # Filter out junk entries (category pages, site pages)
        name_lower = name.lower().strip()
        if any(junk in name_lower for junk in (
            "justdial", "just dial", " in ",
        )):
            return None
        if name_lower.startswith(("restaurants in", "hotels in", "plumbers in")):
            return None

        phone = get("VNumber")
        rating = get("compRating") or get("compRatingln")
        rating_count = get("totalReviews")  # e.g. "961 Ratings"
        rating_count_num = get("totJdReviews")  # e.g. "961"

        address = get("NewAddress") or get("NewAddressln")
        area = get("area") or get("arealn")
        city = get("city") or get("loccity")
        pincode = get("pincode")

        # Timing — parse from opstring which is a dict with HTML
        timing_raw = get("opstring")
        timing = self._parse_timing(timing_raw)

        category = get("type")  # e.g. "Restaurants, Pure Veg Restaurants"

        # Build JustDial URL
        weburl = get("weburl")
        website = f"{self.BASE_URL}/{weburl}" if weburl else ""

        # Extra fields
        is_open = get("opennow")
        verified = get("verified")
        thumbnail = get("thumbnail")
        share_url = get("sharedt_url")
        docid = get("docid")

        # Full address assembly
        full_address = address
        if area and area.lower() not in address.lower():
            full_address = f"{address}, {area}" if address else area
        if city and city.lower() not in full_address.lower():
            full_address = f"{full_address}, {city}" if full_address else city
        if pincode and pincode not in full_address:
            full_address = f"{full_address} - {pincode}" if full_address else pincode

        return {
            "name": name,
            "phone": phone,
            "rating": rating,
            "rating_count": rating_count_num or rating_count,
            "address": full_address.strip(" ,"),
            "area": area,
            "city": city,
            "pincode": pincode,
            "timing": timing,
            "is_open": "Yes" if str(is_open) == "1" else "No",
            "category": category,
            "verified": "Yes" if str(verified) == "1" else "No",
            "website": website,
            "source": "JustDial",
            "_docid": docid,  # internal, for deduplication
        }

    def _parse_timing(self, timing_raw) -> str:
        """Extract human-readable timing from opstring dict/HTML."""
        if not timing_raw:
            return ""
        if isinstance(timing_raw, dict):
            # opstring has keys like 'status', 'timing' with HTML values
            html_parts = []
            for key in ("status", "timing"):
                val = timing_raw.get(key, "")
                if val:
                    html_parts.append(str(val))
            text = " ".join(html_parts)
        else:
            text = str(timing_raw)

        # Strip HTML tags
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text

    # ------------------------------------------------------------------ #
    #  Fallback: JSON-LD extraction
    # ------------------------------------------------------------------ #

    def _extract_json_ld(self, html: str) -> list[dict]:
        """Extract from JSON-LD structured data if available."""
        results: list[dict] = []
        for script in re.finditer(
            r'<script[^>]*type="application/ld\+json"[^>]*>(.+?)</script>',
            html, re.DOTALL,
        ):
            try:
                ld = json.loads(script.group(1))
                items = ld if isinstance(ld, list) else [ld]
                for item in items:
                    if item.get("@type") in ("LocalBusiness", "Restaurant",
                                              "Store", "Organization"):
                        addr = item.get("address", {})
                        if isinstance(addr, dict):
                            address = ", ".join(
                                v for k, v in addr.items()
                                if k != "@type" and isinstance(v, str) and v
                            )
                        else:
                            address = str(addr)

                        agg = item.get("aggregateRating", {})
                        results.append({
                            "name": item.get("name", ""),
                            "phone": item.get("telephone", ""),
                            "rating": str(agg.get("ratingValue", "")),
                            "rating_count": str(agg.get("ratingCount", "")),
                            "address": address,
                            "area": "",
                            "city": "",
                            "pincode": "",
                            "timing": "",
                            "is_open": "",
                            "category": "",
                            "verified": "",
                            "website": item.get("url", ""),
                            "source": "JustDial",
                            "_docid": "",
                        })
            except json.JSONDecodeError:
                continue
        return results

    # ------------------------------------------------------------------ #
    #  HTTP / session
    # ------------------------------------------------------------------ #

    def _warmup(self):
        try:
            self.session.get(
                self.BASE_URL,
                headers=self._headers(),
                timeout=10,
            )
        except Exception:
            pass

    def _fetch_simple(self, url: str) -> Optional[str]:
        """Simple fetch without returning final URL (for warmup etc)."""
        html, _ = self._fetch(url)
        return html

    def _headers(self) -> dict:
        return {
            "User-Agent": random.choice(self.USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,application/xml;"
                      "q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,hi;q=0.8",
            "Accept-Encoding": "gzip, deflate, br",
            "Referer": self.BASE_URL + "/",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "same-origin",
            "Cache-Control": "max-age=0",
        }

    def _fetch(self, url: str) -> tuple[Optional[str], str]:
        """Fetch URL, return (html, final_url) after following redirects."""
        try:
            resp = self.session.get(url, headers=self._headers(), timeout=20)
            if resp.status_code == 404:
                return None, url
            resp.raise_for_status()
            return resp.text, resp.url
        except requests.RequestException as exc:
            logger.error("  Request failed: %s", exc)
            return None, url

    def _sleep(self):
        time.sleep(random.uniform(*self.delay))

    @staticmethod
    def _slugify_city(city: str) -> str:
        city = city.strip()
        mapping = {
            "mumbai": "Mumbai", "delhi": "Delhi", "bangalore": "Bangalore",
            "bengaluru": "Bangalore", "chennai": "Chennai", "kolkata": "Kolkata",
            "hyderabad": "Hyderabad", "pune": "Pune", "ahmedabad": "Ahmedabad",
            "surat": "Surat", "jaipur": "Jaipur", "lucknow": "Lucknow",
            "kanpur": "Kanpur", "nagpur": "Nagpur", "indore": "Indore",
            "thane": "Thane", "bhopal": "Bhopal", "patna": "Patna",
            "vadodara": "Vadodara", "ghaziabad": "Ghaziabad",
            "ludhiana": "Ludhiana", "agra": "Agra", "nashik": "Nashik",
            "rajkot": "Rajkot", "varanasi": "Varanasi", "anand": "Anand",
            "noida": "Noida", "gurgaon": "Gurgaon", "gurugram": "Gurugram",
            "chandigarh": "Chandigarh", "coimbatore": "Coimbatore",
            "visakhapatnam": "Visakhapatnam", "kochi": "Kochi",
        }
        return mapping.get(city.lower(), city.capitalize())
