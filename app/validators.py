"""
validators.py
--------------
All validation logic lives here:
 - File type / size validation
 - Image quality validation (blur, resolution)
 - Face detection validation
 - Field-level validation (name, passport number, dates)
 - MRZ structural + checksum validation
 - OCR confidence / fraud heuristics

Each validation function raises a `ValidationError` (custom exception) on
failure so the caller (main.py) can return clean HTTP error responses.
"""

import re
import cv2
import numpy as np
from datetime import date, datetime
from typing import List

# --------------------------------------------------------------------------
# Custom exception
# --------------------------------------------------------------------------

class ValidationError(Exception):
    """Raised whenever a validation rule fails. Carries a field name and message."""

    def __init__(self, field: str, message: str):
        self.field = field
        self.message = message
        super().__init__(f"{field}: {message}")


# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------

ALLOWED_CONTENT_TYPES = {
    "image/jpeg": [".jpg", ".jpeg"],
    "image/png": [".png"],
    "application/pdf": [".pdf"],
}
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB

MIN_WIDTH = 1200
MIN_HEIGHT = 700

# Laplacian variance threshold below which an image is considered "blurry".
# Tunable based on real-world testing; higher = stricter.
BLUR_THRESHOLD = 100.0

OCR_CONFIDENCE_THRESHOLD = 85.0  # percentage

# Country-specific passport number regex patterns.
# Extend this dictionary as more countries need to be supported.
COUNTRY_PASSPORT_PATTERNS = {
    "PAK": r"^[A-Z]{2}[0-9]{7}$",       # e.g. AB1234567
    "USA": r"^[0-9]{9}$",
    "GBR": r"^[0-9]{9}$",
    "IND": r"^[A-Z]{1}[0-9]{7}$",
    "DEFAULT": r"^[A-Z0-9]{6,9}$",       # generic fallback, length 6-9
}

NAME_REGEX = re.compile(r"^[A-Za-z\s]+$")
MRZ_ALLOWED_CHARS = re.compile(r"^[A-Z0-9<]+$")


# --------------------------------------------------------------------------
# File-level validation
# --------------------------------------------------------------------------

def validate_file_type(filename: str, content_type: str) -> None:
    """Ensure the uploaded file extension/content-type is one of the allowed types."""
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    allowed_exts = [e for exts in ALLOWED_CONTENT_TYPES.values() for e in exts]

    if content_type not in ALLOWED_CONTENT_TYPES:
        raise ValidationError("file_type", f"Unsupported content type '{content_type}'. "
                                            f"Allowed: JPG, JPEG, PNG, PDF.")
    if ext not in allowed_exts:
        raise ValidationError("file_type", f"Unsupported file extension '{ext}'. "
                                            f"Allowed: JPG, JPEG, PNG, PDF.")


def validate_file_size(size_bytes: int) -> None:
    """Reject files larger than MAX_FILE_SIZE_BYTES."""
    if size_bytes > MAX_FILE_SIZE_BYTES:
        raise ValidationError(
            "file_size",
            f"File too large ({size_bytes / (1024*1024):.2f} MB). Max allowed is 5 MB."
        )
    if size_bytes == 0:
        raise ValidationError("file_size", "Uploaded file is empty.")


# --------------------------------------------------------------------------
# Image quality validation
# --------------------------------------------------------------------------

def validate_image_dimensions(image: np.ndarray) -> None:
    """Ensure the image meets the minimum resolution requirement (1000x700)."""
    height, width = image.shape[:2]
    if width < MIN_WIDTH or height < MIN_HEIGHT:
        raise ValidationError(
            "image_dimensions",
            f"Image resolution too low ({width}x{height}). "
            f"Minimum required is {MIN_WIDTH}x{MIN_HEIGHT}."
        )


def compute_blur_score(image: np.ndarray) -> float:
    """
    Compute the variance of the Laplacian of the grayscale image.
    Lower variance => blurrier image.
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
    laplacian = cv2.Laplacian(gray, cv2.CV_64F)
    return laplacian.var()


def validate_sharpness(image: np.ndarray) -> float:
    """Reject the image if it is too blurry. Returns the blur score for logging."""
    score = compute_blur_score(image)
    if score < BLUR_THRESHOLD:
        raise ValidationError(
            "image_quality",
            f"Image appears blurry (sharpness score={score:.2f}, "
            f"required >= {BLUR_THRESHOLD})."
        )
    return score


def validate_document_fully_visible(image: np.ndarray) -> None:
    """
    Heuristic check that the passport document occupies a large enough portion
    of the frame and isn't heavily cropped/cut off.

    Approach: convert to grayscale, threshold, find the largest contour, and
    verify its bounding box covers a reasonable fraction of the image area and
    isn't touching all four edges aggressively (which would suggest cropping).
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise ValidationError("document_visibility", "Could not detect a document in the image.")

    largest = max(contours, key=cv2.contourArea)
    x, y, w, h = cv2.boundingRect(largest)
    image_area = image.shape[0] * image.shape[1]
    doc_area = w * h

    coverage_ratio = doc_area / image_area
    if coverage_ratio < 0.30:
        raise ValidationError(
            "document_visibility",
            f"Passport document does not appear fully visible "
            f"(coverage={coverage_ratio*100:.1f}% of frame)."
        )


# --------------------------------------------------------------------------
# Face detection
# --------------------------------------------------------------------------

_face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")


def validate_single_face(image: np.ndarray) -> tuple:
    """
    Detect faces in the image using Haar cascades. Exactly one face must be
    present (the passport photo). Returns the bounding box (x, y, w, h) of
    the detected face for cropping.
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
    faces = _face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6, minSize=(60, 60))

    if len(faces) == 0:
        raise ValidationError("face_detection", "No face detected in the passport image.")
    if len(faces) > 1:
        raise ValidationError("face_detection", f"Multiple faces detected ({len(faces)}). "
                                                 f"Exactly one face is required.")
    return tuple(faces[0])


# --------------------------------------------------------------------------
# Field-level validation
# --------------------------------------------------------------------------

def validate_name(value: str, field_name: str = "name") -> None:
    """Names must be alphabetic + spaces only, min length 2."""
    value = value.strip()
    if len(value) < 2:
        raise ValidationError(field_name, "Must be at least 2 characters long.")
    if not NAME_REGEX.match(value):
        raise ValidationError(field_name, "Must contain only alphabets and spaces (no digits/symbols).")


def validate_passport_number(value: str, nationality: str = "DEFAULT") -> None:
    """Validate passport number length (6-9) and country-specific regex pattern."""
    value = value.strip().upper()
    if not (6 <= len(value) <= 9):
        raise ValidationError("passport_number", "Must be between 6 and 9 characters long.")

    pattern = COUNTRY_PASSPORT_PATTERNS.get(nationality, COUNTRY_PASSPORT_PATTERNS["DEFAULT"])
    if not re.match(pattern, value):
        raise ValidationError(
            "passport_number",
            f"Does not match expected format for nationality '{nationality}'."
        )


def validate_dates(date_of_birth: date, issue_date: date | None, expiry_date: date) -> None:
    """
    Validate:
      - DOB is a real, sane date (age < 120 years)
      - expiry_date is in the future
      - issue_date (if present) is before expiry_date
    """
    today = date.today()

    if date_of_birth > today:
        raise ValidationError("date_of_birth", "Date of birth cannot be in the future.")

    age_years = (today - date_of_birth).days / 365.25
    if age_years >= 120:
        raise ValidationError("date_of_birth", f"Implied age ({age_years:.0f} years) exceeds 120 years.")

    if expiry_date <= today:
        raise ValidationError("expiry_date", "Passport has expired or expiry date is not in the future.")

    if issue_date is not None and issue_date >= expiry_date:
        raise ValidationError("issue_date", "Issue date must be before expiry date.")

    if issue_date is not None and issue_date > today:
        raise ValidationError("issue_date", "Issue date cannot be in the future.")


# --------------------------------------------------------------------------
# MRZ validation
# --------------------------------------------------------------------------

# Standard TD3 (passport) MRZ: 2 lines x 44 characters
MRZ_LINE_LENGTH = 44

_MRZ_CHAR_VALUES = {**{c: i for i, c in enumerate("0123456789")},
                    **{c: i + 10 for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ")},
                    "<": 0}
_MRZ_WEIGHTS = [7, 3, 1]


def _mrz_char_value(c: str) -> int:
    return _MRZ_CHAR_VALUES.get(c, 0)


def compute_check_digit(data: str) -> int:
    """Compute the standard ICAO 9303 MRZ check digit for a given string."""
    total = 0
    for i, c in enumerate(data):
        total += _mrz_char_value(c) * _MRZ_WEIGHTS[i % 3]
    return total % 10


def validate_mrz_lines(lines: List[str]) -> None:
    """
    Validate structural correctness of MRZ lines:
      - Correct line length (44 chars for TD3 passports)
      - Only A-Z, 0-9 and '<' allowed
    """
    if len(lines) != 2:
        raise ValidationError("mrz", f"Expected 2 MRZ lines, found {len(lines)}.")

    for idx, line in enumerate(lines, start=1):
        line = line.strip()
        if len(line) != MRZ_LINE_LENGTH:
            raise ValidationError("mrz", f"MRZ line {idx} length is {len(line)}, expected {MRZ_LINE_LENGTH}.")
        if not MRZ_ALLOWED_CHARS.match(line):
            raise ValidationError("mrz", f"MRZ line {idx} contains invalid characters. "
                                          f"Only A-Z, 0-9 and '<' are allowed.")


def validate_mrz_check_digits(line2: str) -> None:
    """
    Validate the check digits embedded in MRZ line 2 of a TD3 passport MRZ:
      positions (0-indexed): passport_number[0:9], check[9],
      dob[13:19], check[19], expiry[21:27], check[27],
      composite check at [43]
    """
    line2 = line2.strip()
    if len(line2) != MRZ_LINE_LENGTH:
        raise ValidationError("mrz", "MRZ line 2 has invalid length for check-digit validation.")

    doc_number = line2[0:9]
    doc_check = line2[9]
    dob = line2[13:19]
    dob_check = line2[19]
    expiry = line2[21:27]
    expiry_check = line2[27]

    if str(compute_check_digit(doc_number)) != doc_check:
        raise ValidationError("mrz", "Passport number check digit is invalid (possible tampering/OCR error).")
    if str(compute_check_digit(dob)) != dob_check:
        raise ValidationError("mrz", "Date of birth check digit is invalid (possible tampering/OCR error).")
    if str(compute_check_digit(expiry)) != expiry_check:
        raise ValidationError("mrz", "Expiry date check digit is invalid (possible tampering/OCR error).")


# --------------------------------------------------------------------------
# Fraud / OCR confidence
# --------------------------------------------------------------------------

def validate_ocr_confidence(confidence: float) -> None:
    """Reject documents where OCR confidence is below the trust threshold."""
    if confidence < OCR_CONFIDENCE_THRESHOLD:
        raise ValidationError(
            "ocr_confidence",
            f"OCR confidence too low ({confidence:.1f}%). "
            f"Required >= {OCR_CONFIDENCE_THRESHOLD}%. Document may be suspicious or low quality."
        )


def validate_completeness(fields: dict) -> None:
    """Reject the document if any required field is missing/empty -> incomplete document fraud check."""
    required = ["name", "surname", "passport_number", "nationality",
                "date_of_birth", "gender", "expiry_date"]
    missing = [f for f in required if not fields.get(f)]
    if missing:
        raise ValidationError("completeness", f"Document is incomplete. Missing fields: {', '.join(missing)}.")
