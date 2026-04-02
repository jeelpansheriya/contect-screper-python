import json
from pathlib import Path

from utils.exporter import export_to_csv, export_to_excel, export_to_json


def _sample_data() -> list[dict]:
    return [
        {
            "name": "Demo Cafe",
            "phone": "9876543210",
            "address": "Main Road",
            "source": "Test",
        }
    ]


def test_export_csv(tmp_path: Path) -> None:
    out = tmp_path / "sample.csv"
    saved = export_to_csv(_sample_data(), str(out))
    assert Path(saved).exists()


def test_export_json(tmp_path: Path) -> None:
    out = tmp_path / "sample.json"
    saved = export_to_json(_sample_data(), str(out))
    assert Path(saved).exists()
    payload = json.loads(Path(saved).read_text(encoding="utf-8"))
    assert payload[0]["name"] == "Demo Cafe"


def test_export_excel(tmp_path: Path) -> None:
    out = tmp_path / "sample.xlsx"
    saved = export_to_excel(_sample_data(), str(out))
    assert Path(saved).exists()
