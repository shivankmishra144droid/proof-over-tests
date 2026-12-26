"""The website. It only reads files; it needs no keys and makes no outside calls."""

from fastapi import FastAPI

app = FastAPI(title="Proof Over Tests")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
