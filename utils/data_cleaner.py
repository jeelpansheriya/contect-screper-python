"""
Data cleaning utilities for scraped business data.
"""

import re


def clean_phone(phone: str) -> str:
    """Normalize a phone number string."""
    if not phone:
        return ""
    # Remove everything except digits, +, and spaces
    cleaned = re.sub(r"[^\d+\s-]", "", phone).strip()
    # Remove leading/trailing dashes
    cleaned = cleaned.strip("-").strip()
    # Collapse multiple spaces
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


def clean_text(text: str) -> str:
    """Strip extra whitespace and non-printable characters."""
    if not text:
        return ""
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()


def extract_phones(text: str) -> list[str]:
    """Find all phone numbers in a block of text."""
    pattern = re.compile(
        r"""
        (?:\+?\d{1,3}[\s.-]?)?     # optional country code
        (?:\(?\d{2,5}\)?[\s.-]?)?   # optional area code
        \d{3,5}[\s.-]?\d{3,5}      # main number
        """,
        re.VERBOSE,
    )
    matches = pattern.findall(text)
    # Keep only numbers with at least 10 digits
    return [
        clean_phone(m) for m in matches
        if len(re.sub(r"\D", "", m)) >= 10
    ]


def extract_emails(text: str) -> list[str]:
    """Find all email addresses in a block of text."""
    pattern = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
    return list(set(pattern.findall(text)))
