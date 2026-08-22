import cv2
import re
import os
import numpy as np
import spacy
import dateparser
from pathlib import Path
from rapidfuzz import process, fuzz
from typing import Union, Dict, Any, List, Optional
from rapidocr_onnxruntime import RapidOCR


class MedicineOCREngine:
    _instance = None
    _CORP_TOKENS = ["LTD", "LIMITED", "LABORATORIES", "LABS",
                    "PHARMA", "PHARMACEUTICALS", "PVT", "INC", "CO"]

    MIN_CONFIDENCE = 0.45

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(MedicineOCREngine, cls).__new__(cls)
            cls._instance.ocr = RapidOCR()
            
            try:
                cls._instance.nlp_chem = spacy.load("en_ner_bc5cdr_md")
            except OSError:
                cls._instance.nlp_chem = None

            try:
                cls._instance.nlp_gen = spacy.load("en_core_web_sm")
            except OSError:
                cls._instance.nlp_gen = None

            cls._instance.drug_dict = []
            project_root = Path(__file__).resolve().parents[2]
            dict_path = project_root / "data" / "drug_dictionary.txt"
            if dict_path.exists():
                with open(dict_path, "r", encoding="utf-8") as f:
                    cls._instance.drug_dict = [line.strip() for line in f if line.strip()]

        return cls._instance

    @classmethod
    def _declump_text(cls, text: str) -> str:
        text = re.sub(
            r"(?i)\b(MFG|MFD|EXP|BATCH|B\.?NO|MRP)[\.\-:]?([0-9A-Z])",
            r"\1 \2",
            text,
        )
        text = re.sub(
            r"(?i)(PVT|LTD|LIMITED|LABS|LABORATORIES|PHARMA)", r" \1 ", text
        )
        text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
        return re.sub(r"\s+", " ", text).strip()

    @classmethod
    def _is_corp_word(cls, word: str) -> bool:
        w = word.upper().strip(".,()")
        if not w:
            return False
        match = process.extractOne(w, cls._CORP_TOKENS, scorer=fuzz.ratio)
        return bool(match and match[1] >= 75)

    @classmethod
    def _clean_date_string(cls, val: str) -> str:
        val = val.upper().strip(" :.-_")
        val = re.sub(r"\b0([A-Za-z]{2})\b", r"O\1", val)
        
        m1 = re.match(r"^([A-Z]{3})[\.\-/\s]?(\d{2})$", val)
        if m1:
            val = f"{m1.group(1)} 20{m1.group(2)}"
        else:
            m2 = re.match(r"^(0[1-9]|1[0-2])[\.\-/\s]?(\d{2})$", val)
            if m2:
                val = f"{m2.group(1)}/20{m2.group(2)}"
            else:
                m3 = re.match(r"^(\d{1,2})[\.\-/](0[1-9]|1[0-2])[\.\-/](\d{2})$", val)
                if m3:
                    val = f"{m3.group(2)}/20{m3.group(3)}"
                else:
                    m4 = re.match(r"^(\d{1,2})[\.\-/](0[1-9]|1[0-2])[\.\-/](\d{4})$", val)
                    if m4:
                        val = f"{m4.group(2)}/{m4.group(3)}"
                    else:
                        m5 = re.match(r"^(\d{4})[\.\-/](0[1-9]|1[0-2])$", val)
                        if m5:
                            val = f"{m5.group(2)}/{m5.group(1)}"

        parsed = dateparser.parse(val, settings={'PREFER_DAY_OF_MONTH': 'first'})
        if parsed:
            return parsed.strftime("%m/%Y")
        return val

    @staticmethod
    def _parse_month_year(date_str: Optional[str]):
        if not date_str:
            return None
        dt = dateparser.parse(date_str, settings={'PREFER_DAY_OF_MONTH': 'first'})
        if dt:
            return (dt.month, dt.year)
        return None

    @staticmethod
    def _box_true_dimensions(box):
        try:
            p0, p1, p2, p3 = [tuple(pt) for pt in box[:4]]
        except (ValueError, IndexError):
            ys = [pt[1] for pt in box]
            xs = [pt[0] for pt in box]
            return (max(ys) - min(ys)), (max(xs) - min(xs))

        def dist(a, b):
            return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5

        width = (dist(p0, p1) + dist(p3, p2)) / 2
        height = (dist(p0, p3) + dist(p1, p2)) / 2
        return height, width

    @staticmethod
    def _group_into_lines(blocks: List[Dict[str, Any]], y_tolerance: int = 12) -> List[Dict[str, Any]]:
        sorted_blocks = sorted(blocks, key=lambda b: b["y_center"])
        lines: List[List[Dict[str, Any]]] = []
        for b in sorted_blocks:
            if lines and abs(lines[-1][-1]["y_center"] - b["y_center"]) <= y_tolerance:
                lines[-1].append(b)
            else:
                lines.append([b])

        grouped = []
        for line in lines:
            line_sorted = sorted(line, key=lambda b: b["x_left"])
            text = " ".join(b["text"] for b in line_sorted)
            span_width = (
                (line_sorted[-1]["x_left"] + line_sorted[-1].get("width", 0))
                - line_sorted[0]["x_left"]
            ) if line_sorted else 0
            grouped.append({
                "text": text,
                "blocks": line_sorted,
                "y_center": sum(b["y_center"] for b in line_sorted) / len(line_sorted),
                "max_height": max(b["height"] for b in line_sorted),
                "span_width": span_width,
            })
        return grouped

    def _get_field_conf(self, val: Optional[str], blocks: List[Dict[str, Any]]) -> float:
        if not val or not blocks:
            return 0.0
        val_clean = re.sub(r"\W+", "", val).upper()
        matched_confs = []
        for b in blocks:
            b_clean = re.sub(r"\W+", "", b["text"]).upper()
            if val_clean in b_clean or b_clean in val_clean or fuzz.partial_ratio(val_clean, b_clean) > 70:
                matched_confs.append(b["conf"])
        if matched_confs:
            return round(float(sum(matched_confs) / len(matched_confs)), 2)
        return 0.85

    def _refine_name(self, candidate: Optional[str], raw_lines: List[str], conf: float) -> Optional[str]:
        if not candidate:
            return None

        if conf >= 0.85 and len(candidate.split()) <= 3 and not re.search(r"\d", candidate):
            for line in raw_lines:
                cleaned = re.sub(r"^[^\w\s]+|[^\w\s]+$", "", line).strip()
                if cleaned.upper() == candidate.upper():
                    return cleaned

        best_raw_match = None
        best_raw_score = 0
        for line in raw_lines:
            cleaned = re.sub(r"^[^\w\s]+|[^\w\s]+$", "", line).strip()
            if not cleaned or self._is_excluded(cleaned) or cleaned.isdigit():
                continue

            score = fuzz.token_set_ratio(candidate, cleaned)
            if score > best_raw_score and score >= 75:
                if not self._looks_mashed(cleaned):
                    best_raw_score = score
                    best_raw_match = cleaned

        if best_raw_match and (best_raw_score >= 85 or conf < 0.85):
            candidate = best_raw_match

        if getattr(self, "drug_dict", None):
            min_score = 90 if conf >= 0.85 else 60
            match_set = process.extractOne(candidate, self.drug_dict, scorer=fuzz.token_set_ratio)
            if match_set and match_set[1] >= min_score:
                return match_set[0]

            match_w = process.extractOne(candidate, self.drug_dict, scorer=fuzz.WRatio)
            if match_w and match_w[1] >= min_score:
                return match_w[0]

        return candidate

    def process_image(
        self,
        input_source: Union[str, bytes, np.ndarray],
        debug: bool = False
    ) -> Dict[str, Any]:
        if isinstance(input_source, str):
            image = cv2.imread(input_source)
            if image is None:
                raise ValueError(f"Could not read image: {input_source}")
        elif isinstance(input_source, bytes):
            image = cv2.imdecode(np.frombuffer(input_source, np.uint8), cv2.IMREAD_COLOR)
        else:
            image = input_source

        image_height = image.shape[0] if image is not None else 0

        ocr_output, _ = self.ocr(image)
        if not ocr_output:
            return {
                "drug_name": None, "mfg_name": None,
                "batch_number": None, "mfg_date": None, "exp_date": None,
                "confidence": {
                    "drug_name": 0.0, "mfg_name": 0.0,
                    "batch_number": 0.0, "mfg_date": 0.0, "exp_date": 0.0
                },
                "raw_text": []
            }

        blocks = []
        raw_lines = []
        for box, text, conf in ocr_output:
            t = self._declump_text(text.strip()) 
            if not t:
                continue
            raw_lines.append(t)

            ys = [pt[1] for pt in box]
            xs = [pt[0] for pt in box]
            y_center = sum(ys) / len(ys)
            x_left = min(xs)

            true_h, true_w = self._box_true_dimensions(box)

            blocks.append({
                "text": t,
                "height": true_h,
                "width": true_w,
                "y_center": y_center,
                "y_top": min(ys),
                "x_left": x_left,
                "conf": float(conf) if conf is not None else 1.0,
            })

        reliable_blocks = [b for b in blocks if b["conf"] >= self.MIN_CONFIDENCE] or blocks
        lines = self._group_into_lines(reliable_blocks)

        drug_name = self._extract_drug_name(raw_lines, reliable_blocks, image_height)
        mfg_name = self._extract_mfg_name(lines, reliable_blocks, raw_lines)
        batch_number, mfg_date, exp_date = self._extract_batch_and_dates(lines)

        mfg_parsed = self._parse_month_year(mfg_date)
        exp_parsed = self._parse_month_year(exp_date)
        if mfg_date and exp_date and mfg_date == exp_date:
            exp_date = None
        elif mfg_parsed and exp_parsed:
            mfg_ord = mfg_parsed[1] * 12 + mfg_parsed[0]
            exp_ord = exp_parsed[1] * 12 + exp_parsed[0]
            if exp_ord <= mfg_ord:
                exp_date = None

        confidence = {
            "drug_name": self._get_field_conf(drug_name, reliable_blocks),
            "mfg_name": self._get_field_conf(mfg_name, reliable_blocks),
            "batch_number": self._get_field_conf(batch_number, reliable_blocks),
            "mfg_date": self._get_field_conf(mfg_date, reliable_blocks),
            "exp_date": self._get_field_conf(exp_date, reliable_blocks)
        }

        return {
            "drug_name": drug_name,
            "mfg_name": mfg_name,
            "batch_number": batch_number,
            "mfg_date": mfg_date,
            "exp_date": exp_date,
            "confidence": confidence,
            "raw_text": raw_lines
        }

    _EXCLUDE_KEYWORDS = re.compile(
        r"\b(?:SCHEDULE|WARNING|PRESCRIPTION|DOSAGE|STORE|KEEP|CAUTION|FOR|TABS|TAB|INCLUSIVE|"
        r"TAXES|PRICE|RETAIL|RS|MRP|B\.?NO|BATCH|LOT|MFG|MFD|MFR|EXP|EXPIRY|LIC|NET|WT|QTY|EACH|CONTAINS)\b",
        re.IGNORECASE
    )
    _EXCLUDE_SUBSTRINGS = [
        "SCHEDULE", "WARNING", "PRESCRIPTION", "DOSAGE", "STORE", "CAUTION",
        "TABS", "INCLUSIVE", "TAXES", "PRICE", "RETAIL", "MRP", "BATCH",
        "LOT", "MFG", "MFD", "MFR", "EXPIRY", "LIC", "CONTAINS",
    ]

    @staticmethod
    def _looks_mashed(text: str) -> bool:
        return len(text) > 18 and " " not in text.strip()

    @classmethod
    def _is_excluded(cls, text: str) -> bool:
        if cls._EXCLUDE_KEYWORDS.search(text):
            return True
        if cls._looks_mashed(text):
            upper = text.upper()
            if any(kw in upper for kw in cls._EXCLUDE_SUBSTRINGS):
                return True
        return False

    @staticmethod
    def _name_candidate_score(c: Dict[str, Any], image_height: int) -> float:
        s = c["height"]
        if image_height and c["y_top"] < image_height * 0.4:
            s *= 1.3
        digit_ratio = sum(ch.isdigit() for ch in c["cleaned_text"]) / len(c["cleaned_text"])
        if digit_ratio > 0.3:
            s *= 0.5
        if re.fullmatch(r"[A-Z0-9\s\-]+", c["cleaned_text"]) and len(c["cleaned_text"]) <= 4:
            s *= 0.3
        if c["word_count"] > 4:
            s *= 0.25
        elif c["word_count"] > 2:
            s *= 0.7
        if len(c["cleaned_text"]) > 20:
            s *= 0.4
        if c["height"] > 0:
            aspect_ratio = c["width"] / c["height"]
            if aspect_ratio > 12:
                s *= 0.25
            elif aspect_ratio > 7:
                s *= 0.6
        return s

    def _extract_drug_name(
        self, raw_lines: List[str], blocks: List[Dict[str, Any]], image_height: int
    ) -> Optional[str]:
        if self.nlp_chem:
            full_text = " ".join(raw_lines)
            doc = self.nlp_chem(full_text)
            chem_entities = [ent.text for ent in doc.ents if ent.label_ == "CHEMICAL"]
            if chem_entities:
                c_text = chem_entities[0]
                c_conf = self._get_field_conf(c_text, blocks)
                return self._refine_name(c_text, raw_lines, conf=c_conf)

        merged = self._group_into_lines(blocks, y_tolerance=10)
        candidates = []
        seen = set()
        for m in merged:
            raw_t = m["text"]
            if self._is_excluded(raw_t):
                continue
            cleaned_t = re.sub(r"^[^\w\s]+|[^\w\s]+$", "", raw_t).strip()
            if len(cleaned_t) > 2 and not cleaned_t.isdigit() and cleaned_t.upper() not in seen:
                seen.add(cleaned_t.upper())
                avg_conf = sum(b["conf"] for b in m["blocks"]) / len(m["blocks"]) if m["blocks"] else 1.0
                candidates.append({
                    "cleaned_text": cleaned_t,
                    "height": m["max_height"],
                    "width": m.get("span_width", 0),
                    "y_top": min(b["y_top"] for b in m["blocks"]),
                    "word_count": len(cleaned_t.split()),
                    "conf": avg_conf,
                })

        if not candidates:
            return None

        candidates.sort(key=lambda c: self._name_candidate_score(c, image_height), reverse=True)
        top = candidates[0]
        return self._refine_name(top["cleaned_text"], raw_lines, conf=top["conf"])

    _CORP_KEYWORDS = re.compile(
        r"\b(?:PVT|LTD|LIMITED|PHARMA|PHARMACEUTICALS|LABORATORIES|LABS|INC|CO|CORP)\b",
        re.IGNORECASE
    )
    _MFG_EXCLUDE = re.compile(
        r"\b(?:LIC|LIC\.NO|MFG\.LIC|EMAIL|CUSTOMERCARE|CUSTOMER|PLOT|ESTATE|REGISTERED|TRADE|REGD|HOUSE)\b",
        re.IGNORECASE
    )

    def _extract_mfg_name(self, lines: List[Dict[str, Any]], blocks: List[Dict[str, Any]], raw_lines: List[str]) -> Optional[str]:
        extracted = None
        extracted_conf = 1.0

        for line in lines:
            t = line["text"]
            if self._MFG_EXCLUDE.search(t):
                continue
            if self._CORP_KEYWORDS.search(t):
                cleaned = self._clean_mfg_candidate(t)
                if cleaned:
                    extracted = cleaned
                    extracted_conf = sum(b["conf"] for b in line["blocks"]) / len(line["blocks"]) if line.get("blocks") else 1.0
                    break

        if not extracted:
            for b in blocks:
                t = b["text"]
                if self._MFG_EXCLUDE.search(t):
                    continue
                if self._CORP_KEYWORDS.search(t):
                    cleaned = self._clean_mfg_candidate(t)
                    if cleaned:
                        extracted = cleaned
                        extracted_conf = b.get("conf", 1.0)
                        break

        if not extracted and self.nlp_gen:
            full_text = "\n".join(l["text"] for l in lines if not self._MFG_EXCLUDE.search(l["text"]))
            doc = self.nlp_gen(full_text)
            orgs = [ent.text.strip() for ent in doc.ents if ent.label_ == "ORG"]
            for org in orgs:
                if not self._MFG_EXCLUDE.search(org) and self._CORP_KEYWORDS.search(org):
                    cleaned = self._clean_mfg_candidate(org)
                    if cleaned:
                        extracted = cleaned
                        extracted_conf = self._get_field_conf(cleaned, blocks)
                        break

        if extracted:
            return self._refine_name(extracted, raw_lines, conf=extracted_conf)
        return None

    @classmethod
    def _clean_mfg_candidate(cls, candidate: str) -> str:
        candidate = re.sub(
            r"^(?:MANUFACTURED|MFG|MARKETED|MFD|MKT)\s*(?:IN\s+INDIA\s+)?(?:BY)?\s*:?\s*",
            "", candidate, flags=re.I
        )
        candidate = re.sub(r"\b\d+\s*(?:TABLETS?|TABS?|CAPSULES?|CAPS?)\b", "", candidate, flags=re.I)
        candidate = re.sub(r"^[a-zA-Z0-9]{3,7}\s+(?=[A-Z])", "", candidate)
        words = candidate.split()
        valid_words = [w for w in words if len(w) > 1 or w.isupper()]
        return " ".join(valid_words).strip(" :.-,()")

    _BATCH_KEY = re.compile(r"\b(?:B\.?\s*NO\.?|BATCH|LOT|B\.N\.)\b", re.IGNORECASE)
    _MFG_KEY = re.compile(r"(?:MFG|MFD|MFR)[\.\-:]?", re.IGNORECASE)
    _EXP_KEY = re.compile(r"(?:EXP|EXPIRY)[\.\-:]?", re.IGNORECASE)
    _LIC_KEY = re.compile(r"\b(?:LIC|LIC\.NO|MFG\.LIC)\b", re.IGNORECASE)

    _DATE_VAL_PATTERN = re.compile(
        r"([A-Z]{3}[\.\-/\s]?\d{2,4}|\d{1,2}[\.\-/\s]\d{1,2}[\.\-/\s]\d{2,4}|\d{1,2}[\.\-/\s]\d{2,4})",
        re.IGNORECASE
    )
    _BATCH_VAL_PATTERN = re.compile(r"([A-Z0-9\-/]{3,15})", re.IGNORECASE)
    _NOISE_CUTOFF = re.compile(r"(?:M\.?\s*R\.?\s*P|MAX|RETAIL|PRICE|RS\.?|MFG|EXP|INCL|TAXES|PER|TABS?).*", re.IGNORECASE)

    def _clean_batch_val(self, batch_raw: str) -> str:
        batch_clean = batch_raw.strip(" :.-_")
        batch_clean = re.sub(r"(?:M|MR|MRP|RS|M\.R\.P)$", "", batch_clean, flags=re.IGNORECASE)
        return batch_clean.strip(" :.-_")

    def _extract_batch_and_dates(self, lines: List[Dict[str, Any]]):
        batch_number = None
        mfg_date = None
        exp_date = None

        for i, line in enumerate(lines):
            t = re.sub(r"\b0([A-Za-z]{2})\b", r"O\1", line["text"])

            if not batch_number:
                match_k = self._BATCH_KEY.search(t)
                if match_k:
                    after_key = self._NOISE_CUTOFF.sub("", t[match_k.end():])
                    match_v = self._BATCH_VAL_PATTERN.search(after_key)
                    if match_v:
                        batch_number = self._clean_batch_val(match_v.group(1))
                    elif i + 1 < len(lines):
                        next_t = self._NOISE_CUTOFF.sub("", lines[i + 1]["text"])
                        match_v = self._BATCH_VAL_PATTERN.search(next_t)
                        if match_v:
                            batch_number = self._clean_batch_val(match_v.group(1))

            if not mfg_date and not self._LIC_KEY.search(t):
                match_k = self._MFG_KEY.search(t)
                if match_k:
                    after_key = t[match_k.end():]
                    match_v = self._DATE_VAL_PATTERN.search(after_key)
                    if match_v:
                        mfg_date = self._clean_date_string(match_v.group(1))
                    elif i + 1 < len(lines) and not self._LIC_KEY.search(lines[i + 1]["text"]):
                        match_v = self._DATE_VAL_PATTERN.search(lines[i + 1]["text"])
                        if match_v:
                            mfg_date = self._clean_date_string(match_v.group(1))

            if not exp_date:
                match_k = self._EXP_KEY.search(t)
                if match_k:
                    after_key = t[match_k.end():]
                    match_v = self._DATE_VAL_PATTERN.search(after_key)
                    if match_v:
                        exp_date = self._clean_date_string(match_v.group(1))
                    elif i + 1 < len(lines):
                        match_v = self._DATE_VAL_PATTERN.search(lines[i + 1]["text"])
                        if match_v:
                            exp_date = self._clean_date_string(match_v.group(1))

        return batch_number, mfg_date, exp_date


_engine = MedicineOCREngine()


def extract_medicine_info(
    input_source: Union[str, bytes, np.ndarray],
    debug: bool = False
) -> Dict[str, Any]:
    return _engine.process_image(input_source, debug=debug)