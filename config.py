"""
Business Data Scraper - Configuration
"""

# Delay between requests (seconds) — increase to be gentler on servers
REQUEST_DELAY = (3.0, 6.0)

# Default number of pages to scrape per source
DEFAULT_PAGES = 10

# Maximum results to keep (0 = unlimited)
MAX_RESULTS = 0

# Default export format: csv | json | excel
DEFAULT_FORMAT = "csv"

# Output directory for scraped data
OUTPUT_DIR = "output"
