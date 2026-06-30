"""
parser.py
---------
Hybrid passport data extraction:
  1. Primary: MRZ extraction using PassportEye (which itself uses Tesseract
     under the hood for the MRZ band) and `mrz` library style checksum logic.
  2. Secondary: General-purpose OCR (pytesseract) used to extract / cross
     verify non-MRZ fields (e.g. printed issue date, which is not always
     present in the MRZ) and to compute an overall OCR confidence score.

The module also extracts the passport-sized photo via face detection and
saves it to disk for embedding into the generated PDF.
"""

import os
import uuid
import cv2
import numpy as np
import pytesseract
from datetime import datetime, date
from passporteye import read_mrz

from .validators import (
    validate_single_face,
    ValidationError,
)

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
PHOTO_DIR = os.path.join(UPLOAD_DIR, "photos")
os.makedirs(PHOTO_DIR, exist_ok=True)


def _mrz_date_to_iso(yymmdd: str) -> date:
    """
    Convert MRZ date format (YYMMDD) to a Python date object.
    Pivot year logic: if YY > current_year_2_digits + 10 assume 1900s, else 2000s.
    This avoids common ambiguity for DOB vs expiry dates.
    """
    yy = int(yymmdd[0:2])
    mm = int(yymmdd[2:4])
    dd = int(yymmdd[4:6])

    current_yy = datetime.now().year % 100
    century = 1900 if yy > current_yy + 10 else 2000
    return date(century + yy, mm, dd)


def extract_mrz(image_path: str) -> dict:
    """
    Primary extraction path: use PassportEye to locate and OCR the MRZ band.
    Returns a dict of raw MRZ fields plus the parser's confidence score.
    Raises ValidationError if MRZ cannot be found or fails structural checks.
    """
    mrz = read_mrz(image_path)
    if mrz is None:
        raise ValidationError("mrz", "No MRZ (Machine Readable Zone) could be detected on the document.")

    mrz_dict = mrz.to_dict()

    # Trust PassportEye's own validity scoring rather than re-deriving
    # check digits from potentially-truncated raw OCR text (long runs of
    # '<' filler characters are often dropped/merged by OCR).
    valid_score = int(mrz_dict.get("valid_score", 0))
    MIN_VALID_SCORE = 60

    if valid_score < MIN_VALID_SCORE:
        raise ValidationError(
            "mrz",
            f"MRZ found but failed validation (validity score={valid_score}/100, "
            f"required >= {MIN_VALID_SCORE})."
        )

    return {
        "surname": mrz_dict.get("surname", "").replace("<", " ").strip(),
        "names": mrz_dict.get("names", "").replace("<", " ").strip(),
        "document_number": mrz_dict.get("number", "").replace("<", "").strip(),
        "nationality": mrz_dict.get("nationality", "").strip(),
        "date_of_birth": mrz_dict.get("date_of_birth", ""),
        "sex": mrz_dict.get("sex", "").strip(),
        "expiry_date": mrz_dict.get("expiration_date", ""),
        "valid_score": int(mrz_dict.get("valid_score", 0)),
        "raw_text": mrz_dict.get("raw_text", ""),
    }


def extract_ocr_text_and_confidence(image: np.ndarray) -> tuple[str, float]:
    """
    Secondary extraction path: run general OCR over the full document image
    using pytesseract, returning the recognized text and an average word
    confidence score (0-100) used for fraud / quality screening.
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
    # Light preprocessing improves OCR consistency
    gray = cv2.bilateralFilter(gray, 9, 75, 75)
    _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    data = pytesseract.image_to_data(thresh, output_type=pytesseract.Output.DICT)
    confidences = [int(c) for c in data["conf"] if c not in ("-1", -1)]
    avg_confidence = float(np.mean(confidences)) if confidences else 0.0

    text = pytesseract.image_to_string(thresh)
    return text, avg_confidence


def extract_issue_date_from_ocr(ocr_text: str) -> date | None:
    """
    Best-effort extraction of the printed "Issue Date" / "Date of Issue" field
    from the OCR'd full-page text, since this field is not encoded in the MRZ.
    Looks for common date patterns near keywords like 'issue'.
    """
    import re

    pattern = re.compile(
        r"(issue|date of issue)[^0-9]{0,15}(\d{1,2}[\/\-.\s]\d{1,2}[\/\-.\s]\d{2,4}|"
        r"\d{4}[\/\-.\s]\d{1,2}[\/\-.\s]\d{1,2})",
        re.IGNORECASE,
    )
    match = pattern.search(ocr_text)
    if not match:
        return None

    raw_date = match.group(2)
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%Y/%m/%d", "%d %m %Y"):
        try:
            return datetime.strptime(raw_date, fmt).date()
        except ValueError:
            continue
    return None


def extract_and_save_face(image: np.ndarray) -> str:
    """
    Detect the single face in the document (raises ValidationError if not
    exactly one face is found) and save a cropped photo to disk.
    Returns the saved file path.
    """
    x, y, w, h = validate_single_face(image)

    # Add a small margin around the detected face for a nicer passport-style crop
    margin_x = int(w * 0.4)
    margin_y_top = int(h * 0.6)
    margin_y_bottom = int(h * 0.3)

    y1 = max(0, y - margin_y_top)
    y2 = min(image.shape[0], y + h + margin_y_bottom)
    x1 = max(0, x - margin_x)
    x2 = min(image.shape[1], x + w + margin_x)

    face_crop = image[y1:y2, x1:x2]

    photo_filename = f"{uuid.uuid4().hex}.jpg"
    photo_path = os.path.join(PHOTO_DIR, photo_filename)
    cv2.imwrite(photo_path, face_crop)
    return photo_path


def parse_passport(image_path: str, image: np.ndarray) -> dict:
    """
    Orchestrates the hybrid extraction pipeline:
      1. MRZ extraction (primary, authoritative for name/DOB/expiry/nationality/number)
      2. Full-page OCR (secondary, used for issue date + confidence scoring)
      3. Face extraction (for the PDF report photo)

    Returns a flat dict ready for Pydantic model construction.
    """
    mrz_data = extract_mrz(image_path)
    ocr_text, ocr_confidence = extract_ocr_text_and_confidence(image)
    issue_date = extract_issue_date_from_ocr(ocr_text)
    photo_path = extract_and_save_face(image)

    dob = _mrz_date_to_iso(mrz_data["date_of_birth"]) if mrz_data["date_of_birth"] else None
    expiry = _mrz_date_to_iso(mrz_data["expiry_date"]) if mrz_data["expiry_date"] else None

    return {
        "name": mrz_data["names"],
        "surname": mrz_data["surname"],
        "passport_number": mrz_data["document_number"],
        "nationality": mrz_data["nationality"],
        "date_of_birth": dob,
        "gender": mrz_data["sex"],
        "issue_date": issue_date,
        "expiry_date": expiry,
        "photo_path": photo_path,
        "ocr_confidence": ocr_confidence,
        "mrz_score": mrz_data["valid_score"],
    }
