# 🛂 Passport Scanning & Validation API

An automated backend system that reads a passport photo or PDF, checks whether it looks genuine and complete, pulls out the key details (name, passport number, dates, photo, etc.), and produces a clean, professional PDF summary — all through a single API call.

This README is written so that **anyone** — not just developers — can understand what this project does, why it exists, and how the pieces fit together. If you're technical and want setup/installation instructions, see the [For Developers](#for-developers) section near the bottom.

---

## 📌 What does this project actually do?

Imagine you upload a photo of a passport. This system will:

1. **Check the image is usable** — not too small, not blurry, and the whole document is visible in the frame.
2. **Read the passport**, using two complementary techniques:
   - The **MRZ** (that strip of machine-readable text at the bottom of every passport) — this is the same technology airport e-gates and check-in kiosks use.
   - **OCR** (Optical Character Recognition) for everything printed on the passport that isn't in the MRZ strip.
3. **Verify the details make sense** — names contain only letters, dates are realistic (no expired or impossible dates), the passport number matches the expected format for that country, and the document contains exactly one face (a basic safeguard against tampered or copied photos).
4. **Generate a polished PDF report** with the passport photo on one side and all the extracted details neatly laid out on the other — ready to save, print, or attach to a case file.
5. **Return everything as a clean JSON response**, so it can be plugged into a website, mobile app, or internal company tool.

In short: **upload a passport image in, get verified structured data and a report out.**

---

## 🤔 Why would someone need this?

This kind of tool is useful anywhere a business or organization needs to confirm someone's identity from a passport, such as:

- Banks and fintech apps doing identity verification ("KYC" — Know Your Customer) during account sign-up
- Travel and visa processing platforms
- HR systems onboarding international employees
- Hotels, co-working spaces, or rental platforms verifying guest identity
- Any workflow that currently involves a human manually typing passport details into a form

Instead of someone manually retyping a passport number and date of birth (which is slow and error-prone), this system reads and checks it automatically.

---

## ⚠️ Important: this is a development/testing project, not a finished product

This repository is a **working technical foundation**, built to demonstrate the architecture and logic of passport scanning — it is **not** a certified, audited, or production-hardened identity verification product. Before anyone relies on it for real identity checks (especially anything involving real customers, compliance, or legal requirements), it would need:

- Security review and penetration testing
- Real-world accuracy testing across many passport formats from different countries
- Legal review (passport data is sensitive personal data in most countries, with strict handling rules — e.g. GDPR in Europe)
- A more robust face-detection model than the basic one included here
- Proper storage, encryption, and retention policies for uploaded documents

Treat this as a **starting point to build from**, not something to expose to real users today.

---

## 🧩 How the system is organized (high level)

The project is broken into clearly separated pieces, each with one job:

| Piece | What it's responsible for |
|---|---|
| **The API** | Receives the uploaded file and coordinates the whole process, step by step |
| **The Validator** | All the "is this acceptable?" checks — file size, image clarity, realistic dates, correct formats, face count |
| **The Parser** | The actual reading of the passport — MRZ decoding plus OCR |
| **The PDF Generator** | Builds the final, professional-looking summary report |
| **Data Models** | Defines exactly what a "passport record" looks like, so every part of the system agrees on the same structure |

This separation means each part can be improved, replaced, or tested independently — for example, swapping in a more advanced face-detection model later wouldn't require touching the PDF generation logic at all.

---

## ✅ What gets checked before data is trusted

A passport upload is only accepted as valid if it passes all of the following:

- **File type & size**: Must be a JPG, PNG, or PDF, and no larger than 5MB
- **Image quality**: Sharp enough to read clearly, high enough resolution, and the full document visible (not cropped or cut off)
- **Exactly one face** is present in the photo — zero or multiple faces are rejected
- **Names** contain only letters and spaces (no stray numbers or symbols)
- **Passport number** matches the expected pattern and length for the document's nationality
- **Dates make sense**: date of birth is realistic, the passport hasn't expired, and the issue date comes before the expiry date
- **The MRZ strip itself is authentic** — PassportEye computes built-in check digits (a kind of mathematical fingerprint), which helps catch tampered or fraudulent documents
- **Overall reading confidence** is high enough that the system isn't guessing at unclear text

If any of these checks fail, the system explains exactly which check failed and why, rather than just saying "rejected."

---

## 📄 What you get back

On a successful scan, you receive:

- A structured summary of the passport (name, surname, passport number, nationality, date of birth, gender, issue date, expiry date)
- A downloadable PDF report with the photo and details laid out cleanly
- A clear success message

If something fails validation, you get a clear explanation of what was wrong (e.g. "passport has expired" or "no face detected") instead of a vague error.

---

## 🔒 A note on privacy & responsible use

Passport images contain sensitive personal information. Anyone deploying or testing this system should:

- Never commit real passport images or extracted personal data into a public GitHub repository
- Use only synthetic/specimen test images (like the ICAO "Utopia" specimen passport, a standard fictional test document used worldwide for this exact purpose) during development
- Ensure any real-world deployment securely deletes or encrypts uploaded documents and follows applicable data protection laws

---

## 🛣️ Where this could go next

Realistic next steps for turning this into something production-ready include: stronger AI-based face matching and liveness detection, support for many more country-specific passport formats, an audit log of every verification attempt, integration with a database instead of local file storage, and a review dashboard for humans to double-check uncertain extractions.

---

## For Developers

If you're here to actually run, modify, or extend the code, see the technical setup details below.

### Project Structure
```
app/
├── main.py            # FastAPI app & /upload-passport endpoint
├── validators.py       # File, image, field, MRZ, face, and fraud validation logic
├── parser.py            # Hybrid MRZ + OCR extraction logic
├── pdf_generator.py     # ReportLab-based PDF report generation
├── models.py            # Pydantic data models
├── uploads/             # Uploaded files + extracted face photos (runtime)
└── generated_pdfs/      # Generated PDF reports (runtime)
requirements.txt
README.md
```

### System Dependencies
This project relies on two external binaries that must be installed separately from the Python packages:

```bash
# Ubuntu / Debian
sudo apt-get update
sudo apt-get install -y tesseract-ocr poppler-utils libgl1
```

```bash
# macOS
brew install tesseract poppler
```

For Windows, install [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) and [Poppler](https://github.com/oschwartz10612/poppler-windows) and add both to your system PATH.

### Python Setup
```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Running the API
Run this from the **project root** (the folder containing `app/`, not from inside `app/` itself):
```bash
uvicorn app.main:app --reload
```
Interactive API docs: `http://localhost:8000/docs`

### Example Request
```bash
curl -X POST "http://localhost:8000/upload-passport" \
  -F "file=@/path/to/passport.jpg"
```

### Example Success Response
```json
{
  "success": true,
  "message": "Passport validated and processed successfully.",
  "data": {
    "name": "JOHN",
    "surname": "DOE",
    "passport_number": "AB1234567",
    "nationality": "PAK",
    "date_of_birth": "1995-06-15",
    "gender": "M",
    "issue_date": "2025-06-30",
    "expiry_date": "2031-06-29",
    "photo_path": "app/uploads/photos/xxxx.jpg"
  },
  "pdf_path": "app/generated_pdfs/passport_report_xxxx.pdf",
  "issues": []
}
```

### Testing Without a Real Passport
Never test with real passport documents. Use a synthetic/specimen test image instead — the ICAO specimen "Utopia" passport is a standard fictional document used industry-wide for exactly this purpose, or generate your own synthetic test image with a valid, checksummed MRZ.

### Known Limitations
- Face detection uses OpenCV Haar cascades for portability; for production accuracy, consider a DNN-based detector (e.g. `dlib` or `mediapipe`)
- `COUNTRY_PASSPORT_PATTERNS` in `validators.py` only covers a handful of sample countries — extend as needed
- Blur, resolution, and OCR-confidence thresholds in `validators.py` are tunable defaults and should be calibrated against your real-world image sources
- `extract_mrz()` in `parser.py` relies on PassportEye's own internal validity scoring (`valid_score`) rather than re-validating raw OCR text length, since long runs of MRZ filler characters (`<`) can be truncated by OCR even when the underlying parsed fields are correct

---

## License

This project is provided as a technical reference implementation. Add your preferred license (MIT, Apache 2.0, etc.) before publishing.