"""
Export scraped data to CSV, Excel, and JSON.
"""

import csv
import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def export_to_csv(data: list[dict], filepath: str) -> str:
    """
    Export list of dicts to a CSV file.

    Returns:
        Absolute path of the saved file.
    """
    if not data:
        logger.warning("No data to export.")
        return ""

    path = Path(filepath).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = list(data[0].keys())
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(data)

    logger.info("CSV saved: %s  (%d rows)", path, len(data))
    return str(path)


def export_to_json(data: list[dict], filepath: str) -> str:
    """Export list of dicts to a JSON file."""
    if not data:
        logger.warning("No data to export.")
        return ""

    path = Path(filepath).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    logger.info("JSON saved: %s  (%d records)", path, len(data))
    return str(path)


def export_to_excel(data: list[dict], filepath: str) -> str:
    """
    Export list of dicts to an Excel (.xlsx) file.
    Requires `openpyxl`.
    """
    if not data:
        logger.warning("No data to export.")
        return ""

    try:
        from openpyxl import Workbook
    except ImportError:
        logger.error("openpyxl not installed. Run: pip install openpyxl")
        return export_to_csv(data, filepath.replace(".xlsx", ".csv"))

    path = Path(filepath).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "Business Data"

    # Header row
    headers = list(data[0].keys())
    ws.append(headers)

    # Style header
    from openpyxl.styles import Font, PatternFill
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill

    # Data rows
    for row_data in data:
        ws.append([row_data.get(h, "") for h in headers])

    # Auto-width columns
    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 50)

    wb.save(path)
    logger.info("Excel saved: %s  (%d rows)", path, len(data))
    return str(path)
