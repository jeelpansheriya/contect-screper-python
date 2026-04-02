from fastapi import FastAPI
from pydantic import BaseModel, Field

from main import save_results, scrape

app = FastAPI(title="Business Data Scraper API", version="1.0.0")


class ScrapeRequest(BaseModel):
    query: str = Field(min_length=1)
    location: str = ""
    sources: list[str] = ["all"]
    pages: int = Field(default=3, ge=1, le=25)
    output_format: str = Field(default="csv", pattern="^(csv|json|excel)$")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/scrape")
def run_scrape(payload: ScrapeRequest) -> dict:
    data = scrape(
        query=payload.query,
        location=payload.location,
        sources=payload.sources,
        num_pages=payload.pages,
    )
    if not data:
        return {"count": 0, "file": "", "message": "No results found"}

    file_path = save_results(
        data=data,
        query=payload.query,
        location=payload.location,
        fmt=payload.output_format,
    )
    return {"count": len(data), "file": file_path, "results": data[:10]}
