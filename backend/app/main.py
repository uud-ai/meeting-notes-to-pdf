from __future__ import annotations

import os
from io import BytesIO

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.schemas import AnalyzeRequest, AnalyzeResponse, ExportRequest
from app.services.llm import analyze_notes
from app.services.pdf import make_filename, render_meeting_pdf

load_dotenv()

app = FastAPI(title="Meeting Notes to PDF", version="1.0.0")

frontend_origin = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")
allowed_origins = {frontend_origin, "http://127.0.0.1:5173", "http://localhost:5173"}

app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(allowed_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/analyze", response_model=AnalyzeResponse)
def analyze(req: AnalyzeRequest) -> AnalyzeResponse:
    notes = req.notes.strip()
    if not notes:
        raise HTTPException(status_code=400, detail="Notes text is empty.")
    if len(notes) > 60000:
        raise HTTPException(status_code=400, detail="Notes are too long (max 60000 characters).")

    language = "ru" if req.language.lower().startswith("ru") else "en"
    tone = (req.tone or "professional").strip()[:60]

    try:
        data = analyze_notes(notes=notes, language=language, tone=tone)
    except RuntimeError as e:
        # configuration errors (e.g. missing API key)
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        # Surface a safe, actionable message; the raw error is useful during local dev
        raise HTTPException(status_code=502, detail=f"AI processing failed: {e}") from e

    return AnalyzeResponse(data=data)


@app.post("/api/export/pdf")
def export_pdf(req: ExportRequest) -> StreamingResponse:
    try:
        pdf_bytes = render_meeting_pdf(req.data)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {e}") from e

    filename = make_filename(req.data)
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return StreamingResponse(BytesIO(pdf_bytes), media_type="application/pdf", headers=headers)
