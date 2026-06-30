"""
main.py
-------
EXTRACTION-ONLY MODE

This version of the API skips ALL validation (file quality, field rules,
MRZ checksum, face-count, OCR confidence, date sanity, fraud checks) and
simply extracts whatever data it can from the uploaded passport image/PDF,
then returns it as JSON plus a generated PDF report.

This is intended for development/testing/data-extraction purposes only.
It will happily process expired, low-res, partially unreadable, or
otherwise invalid documents.

Run with (from the project root, NOT from inside app/):
    uvicorn app.main:app --reload
"""

import os
import uuid
import logging

import cv2
import numpy as np
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware

from .models import PassportData, UploadResponse
from .parser import parse_passport
from .pdf_generator import generate_passport_pdf
from validators import validate_dates,validate_name

# --------------------------------------------------------------------------
# App setup
# --------------------------------------------------------------------------

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("passport_app")

app = FastAPI(
    title="Passport Data Extraction API (No Validation)",
    description="Hybrid MRZ + OCR passport data extraction — validation disabled.",
    version="1.0.0-extraction-only",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _save_upload_to_disk(upload_file: UploadFile, contents: bytes) -> str:
    """Persist the raw uploaded bytes to disk and return the saved path."""
    ext = "." + upload_file.filename.rsplit(".", 1)[-1].lower() if "." in upload_file.filename else ".jpg"
    saved_name = f"{uuid.uuid4().hex}{ext}"
    saved_path = os.path.join(UPLOAD_DIR, saved_name)
    with open(saved_path, "wb") as f:
        f.write(contents)
    return saved_path


def _load_image_from_path(path: str) -> np.ndarray:
    """
    Load an image as a NumPy/OpenCV array. If the upload is a PDF, convert
    the first page to an image first (requires pdf2image + poppler).
    """
    ext = os.path.splitext(path)[1].lower()

    if ext == ".pdf":
        try:
            from pdf2image import convert_from_path
        except ImportError as exc:
            raise HTTPException(
                status_code=500,
                detail="PDF support requires 'pdf2image' and poppler-utils to be installed."
            ) from exc

        pages = convert_from_path(path, dpi=300)
        if not pages:
            raise HTTPException(status_code=400, detail="Could not render any page from the uploaded PDF.")
        pil_image = pages[0].convert("RGB")
        image = cv2.cvtColor(np.array(pil_image), cv2.COLOR_RGB2BGR)
    else:
        image = cv2.imread(path)

    if image is None:
        raise HTTPException(status_code=400, detail="Uploaded file could not be read as a valid image.")
    return image


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------

@app.get("/health")
def health_check():
    """Simple liveness probe."""
    return {"status": "ok"}


@app.post("/upload-passport", response_model=UploadResponse)
async def upload_passport(file: UploadFile = File(...)):
    """
    Extraction-only pipeline (NO validation):
      1. Save uploaded file to disk
      2. Load as image (handles PDF -> image conversion)
      3. Run hybrid MRZ + OCR extraction (best-effort — missing/garbled
         fields are returned as empty strings / None rather than rejected)
      4. Generate the PDF report from whatever was extracted
      5. Return structured JSON + PDF path
    """
    try:
        # ---- 1. Save & load -------------------------------------------------
        contents = await file.read()
        saved_path = _save_upload_to_disk(file, contents)
        image = _load_image_from_path(saved_path)

        # ---- 2. Hybrid extraction (MRZ primary + OCR secondary) ------------
        # Wrapped in try/except so extraction problems (no MRZ found, no
        # face found, etc.) don't crash the request — we just return
        # whatever was/wasn't extracted, with empty defaults.
        try:
            extracted = parse_passport(saved_path, image)
        except Exception as parse_exc:
            logger.warning(f"Extraction issue (continuing without validation): {parse_exc}")
            extracted = {
                "name": "", "surname": "", "passport_number": "",
                "nationality": "", "date_of_birth": None, "gender": "",
                "issue_date": None, "expiry_date": None, "photo_path": None,
                "ocr_confidence": 0.0, "mrz_score": 0,
            }

        # ---- 3. Build the Pydantic model (no field validation applied) -----
        # NOTE: date_of_birth / expiry_date are required by PassportData.
        # If MRZ extraction failed to produce them, we fall back to a
        # placeholder date so the response can still be returned.
        from datetime import date as _date
        passport_data = PassportData(
            name=extracted.get("name") or "UNKNOWN",
            surname=extracted.get("surname") or "UNKNOWN",
            passport_number=extracted.get("passport_number") or "UNKNOWN",
            nationality=extracted.get("nationality") or "UNKNOWN",
            date_of_birth=extracted.get("date_of_birth") or _date(1900, 1, 1),
            gender=extracted.get("gender") or "X",
            issue_date=extracted.get("issue_date"),
            expiry_date=extracted.get("expiry_date") or _date(1900, 1, 1),
            photo_path=extracted.get("photo_path"),
        )

        # ---- 4. Generate PDF report -----------------------------------------
        pdf_path = generate_passport_pdf(passport_data)

        # ---- 5. Return response ----------------------------------------------
        return UploadResponse(
            success=True,
            message="Passport data extracted (validation disabled — extraction-only mode).",
            data=passport_data,
            pdf_path=pdf_path,
            issues=[],
        )

    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Unexpected error while extracting passport data.")
        raise HTTPException(
            status_code=500,
            detail={
                "success": False,
                "message": "An unexpected error occurred while processing the document.",
                "error": str(exc),
            },
        )


@app.get("/download-pdf/{filename}")
def download_pdf(filename: str):
    """Allow downloading a previously generated PDF report by filename."""
    pdf_dir = os.path.join(os.path.dirname(__file__), "generated_pdfs")
    file_path = os.path.join(pdf_dir, filename)

    if not os.path.abspath(file_path).startswith(os.path.abspath(pdf_dir)):
        raise HTTPException(status_code=400, detail="Invalid filename.")

    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="PDF report not found.")

    return FileResponse(file_path, media_type="application/pdf", filename=filename)