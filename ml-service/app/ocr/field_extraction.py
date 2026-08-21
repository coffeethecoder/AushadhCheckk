import cv2
import re
import numpy as np
from typing import Union, Dict, Any, List, Optional
from rapidocr_onnxruntime import RapidOCR

class MedicineOCREngine:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(MedicineOCREngine, cls).__new__(cls)
            cls._instance.ocr = RapidOCR()
        return cls._instance

    @staticmethod
    def _clean_date_string(val: str) -> str:
        """Fixes digit-for-letter OCR swaps in dates (e.g. 0CT -> OCT)."""
        val = val.upper()
        typos = {"0CT": "OCT", "S3P": "SEP", "1AN": "JAN", "D3C": "DEC", "N0V": "NOV", "8UG": "AUG"}
        for typo, fix in typos.items():
            val = val.replace(typo, fix)
        return val

    def process_image(self, input_source: Union[str, bytes, np.ndarray]) -> Dict[str, Any]:
        if isinstance(input_source, str):
            image = cv2.imread(input_source)
            if image is None:
                raise ValueError(f"Could not read image: {input_source}")
        elif isinstance(input_source, bytes):
            image = cv2.imdecode(np.frombuffer(input_source, np.uint8), cv2.IMREAD_COLOR)
        else:
            image = input_source

        ocr_output, _ = self.ocr(image)
        if not ocr_output:
            return {
                "drug_name": None, "mfg_name": None, "batch_number": None,
                "mfg_date": None, "exp_date": None, "raw_text": []
            }

        blocks = []
        raw_lines = []
        for box, text, conf in ocr_output:
            t = text.strip()
            if not t:
                continue
            raw_lines.append(t)
            h = abs(box[2][1] - box[0][1])
            blocks.append({"text": t, "height": h})

        # -------------------------------------------------------------
        # 1. DYNAMIC DRUG NAME EXTRACTION
        # -------------------------------------------------------------
        # Strictly exclude lines containing financial, batch, date, or regulatory metadata
        exclude_keywords = re.compile(
            r"\b(?:SCHEDULE|WARNING|PRESCRIPTION|DOSAGE|STORE|KEEP|CAUTION|FOR|TABS|TAB|INCLUSIVE|"
            r"TAXES|PRICE|RETAIL|RS|MRP|B\.?NO|BATCH|LOT|MFG|MFD|MFR|EXP|EXPIRY|LIC|NET|WT|QTY|EACH|CONTAINS)\b",
            re.IGNORECASE
        )

        clean_candidates = []
        for b in blocks:
            if not exclude_keywords.search(b["text"]):
                cleaned_t = re.sub(r"^[^\w\s]+|[^\w\s]+$", "", b["text"]).strip()
                if len(cleaned_t) > 2 and not cleaned_t.isdigit():
                    clean_candidates.append({**b, "cleaned_text": cleaned_t})

        # Select candidate with largest visual font height
        clean_candidates.sort(key=lambda x: x["height"], reverse=True)
        drug_name = clean_candidates[0]["cleaned_text"] if clean_candidates else None

        # -------------------------------------------------------------
        # 2. DYNAMIC MANUFACTURER NAME EXTRACTION
        # -------------------------------------------------------------
        mfg_name = None
        corp_suffix = re.compile(
            r"([A-Za-z0-9\s\.\&\-]{3,60}?\b(?:PVT\.?\s*LTD\.?|LTD\.?|LIMITED|LABORATORIES|LABS|PHARMA|PHARMACEUTICALS)\b)",
            re.IGNORECASE
        )
        for b in blocks:
            match = corp_suffix.search(b["text"])
            if match:
                candidate = match.group(1).strip()
                candidate = re.sub(r"^(?:MANUFACTURED|MFG|MARKETED|MFD)\s*(?:IN\s+INDIA\s+)?(?:BY)?\s*:?\s*", "", candidate, flags=re.I)
                
                # Split words to discard leading OCR artifacts (e.g. 'COMtaUD')
                words = candidate.split()
                valid_words = [w for w in words if len(w) > 1 or w.isupper()]
                mfg_name = " ".join(valid_words).strip(" :.-,()")
                break

        # -------------------------------------------------------------
        # 3. DYNAMIC BATCH & DATE EXTRACTION (OFFSET-BASED LOOKAHEAD)
        # -------------------------------------------------------------
        batch_number = None
        mfg_date = None
        exp_date = None

        batch_key = re.compile(r"\b(?:B\.?\s*NO\.?|BATCH|LOT|B\.N\.)\b", re.IGNORECASE)
        mfg_key = re.compile(r"\b(?:MFG|MFD|MFR)\b", re.IGNORECASE)
        exp_key = re.compile(r"\b(?:EXP|EXPIRY)\b", re.IGNORECASE)

        date_val_pattern = re.compile(r"([A-Z0-9]{3}[\.\-/][0-9]{2,4}|[0-9]{2}[\.\-/][0-9]{2,4})", re.IGNORECASE)
        batch_val_pattern = re.compile(r"([A-Z0-9\-/]{4,15})", re.IGNORECASE)

        for i, b in enumerate(blocks):
            t = b["text"]

            # --- BATCH NUMBER ---
            if not batch_number:
                match_k = batch_key.search(t)
                if match_k:
                    # Search ONLY substring after the keyword offset
                    after_key = t[match_k.end():]
                    after_key_clean = re.sub(r"(?:MAX|RETAIL|PRICE|MRP|RS|MFG|EXP).*", "", after_key, flags=re.I)
                    match_v = batch_val_pattern.search(after_key_clean)
                    if match_v:
                        batch_number = match_v.group(1).strip(" :.-_")
                    elif i + 1 < len(blocks):
                        next_t = re.sub(r"(?:MAX|RETAIL|PRICE|MRP|RS|MFG|EXP).*", "", blocks[i+1]["text"], flags=re.I)
                        match_v = batch_val_pattern.search(next_t)
                        if match_v:
                            batch_number = match_v.group(1).strip(" :.-_")

            # --- MANUFACTURING DATE ---
            if not mfg_date:
                match_k = mfg_key.search(t)
                if match_k:
                    after_key = t[match_k.end():]
                    match_v = date_val_pattern.search(after_key)
                    if match_v:
                        mfg_date = self._clean_date_string(match_v.group(1).strip(" :.-_"))
                    elif i + 1 < len(blocks):
                        match_v = date_val_pattern.search(blocks[i+1]["text"])
                        if match_v:
                            mfg_date = self._clean_date_string(match_v.group(1).strip(" :.-_"))

            # --- EXPIRY DATE ---
            if not exp_date:
                match_k = exp_key.search(t)
                if match_k:
                    after_key = t[match_k.end():]
                    match_v = date_val_pattern.search(after_key)
                    if match_v:
                        exp_date = self._clean_date_string(match_v.group(1).strip(" :.-_"))
                    elif i + 1 < len(blocks):
                        match_v = date_val_pattern.search(blocks[i+1]["text"])
                        if match_v:
                            exp_date = self._clean_date_string(match_v.group(1).strip(" :.-_"))

        return {
            "drug_name": drug_name,
            "mfg_name": mfg_name,
            "batch_number": batch_number,
            "mfg_date": mfg_date,
            "exp_date": exp_date,
            "raw_text": raw_lines
        }

_engine = MedicineOCREngine()

def extract_medicine_info(input_source: Union[str, bytes, np.ndarray]) -> Dict[str, Any]:
    return _engine.process_image(input_source)