import cv2
import re
import numpy as np
from difflib import get_close_matches
from typing import Union, Dict, Any, List, Optional
from rapidocr_onnxruntime import RapidOCR


class MedicineOCREngine:
    _instance = None
    _MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
               "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
    _CORP_TOKENS = ["LTD", "LIMITED", "LABORATORIES", "LABS",
                    "PHARMA", "PHARMACEUTICALS", "PVT", "INC", "CO"]

    _CONFUSABLE = str.maketrans({"0": "O", "1": "I", "3": "E",
                                  "5": "S", "8": "B", "6": "G"})

    MIN_CONFIDENCE = 0.45

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(MedicineOCREngine, cls).__new__(cls)
            cls._instance.ocr = RapidOCR()
        return cls._instance

    @classmethod
    def _normalize_month_token(cls, tok: str) -> str:
        candidate = tok.upper().translate(cls._CONFUSABLE)
        match = get_close_matches(candidate, cls._MONTHS, n=1, cutoff=0.6)
        return match[0] if match else tok.upper()

    @classmethod
    def _clean_date_string(cls, val: str) -> str:
        val = val.upper().strip(" :.-_")
        m = re.match(r"^([A-Z0-9]{2,4})([\.\-/])(.+)$", val)
        if m and re.search(r"[A-Z]", m.group(1)):
            fixed_month = cls._normalize_month_token(m.group(1))
            val = f"{fixed_month}{m.group(2)}{m.group(3)}"
        return val

    @classmethod
    def _is_corp_word(cls, word: str) -> bool:
        w = word.upper().strip(".,()")
        if not w:
            return False
        return bool(get_close_matches(w, cls._CORP_TOKENS, n=1, cutoff=0.75))

    @staticmethod
    def _parse_month_year(date_str: Optional[str]):
        if not date_str:
            return None
        m = re.match(r"^([A-Z]{3})[\.\-/](\d{2,4})$", date_str)
        if m:
            months = MedicineOCREngine._MONTHS
            if m.group(1) in months:
                year = int(m.group(2))
                year = year + 2000 if year < 100 else year
                return (months.index(m.group(1)) + 1, year)
            return None
        m = re.match(r"^(\d{1,2})[\.\-/](\d{2,4})$", date_str)
        if m:
            month = int(m.group(1))
            if 1 <= month <= 12:
                year = int(m.group(2))
                year = year + 2000 if year < 100 else year
                return (month, year)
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

    def process_image(self, input_source: Union[str, bytes, np.ndarray], debug: bool = False) -> Dict[str, Any]:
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

        drug_name = self._extract_drug_name(reliable_blocks, image_height)
        mfg_name = self._extract_mfg_name(lines, reliable_blocks)
        batch_number, mfg_date, exp_date = self._extract_batch_and_dates(lines)

        if debug:
            self._debug_dump_name_candidates(blocks, reliable_blocks, image_height)

        mfg_parsed = self._parse_month_year(mfg_date)
        exp_parsed = self._parse_month_year(exp_date)
        if mfg_date and exp_date and mfg_date == exp_date:
            exp_date = None
        elif mfg_parsed and exp_parsed:
            mfg_ord = mfg_parsed[1] * 12 + mfg_parsed[0]
            exp_ord = exp_parsed[1] * 12 + exp_parsed[0]
            if exp_ord <= mfg_ord:
                pass  

        return {
            "drug_name": drug_name,
            "mfg_name": mfg_name,
            "batch_number": batch_number,
            "mfg_date": mfg_date,
            "exp_date": exp_date,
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

    def _extract_drug_name(self, blocks: List[Dict[str, Any]], image_height: int) -> Optional[str]:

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
                candidates.append({
                    "cleaned_text": cleaned_t,
                    "height": m["max_height"],
                    "width": m.get("span_width", 0),
                    "y_top": min(b["y_top"] for b in m["blocks"]),
                    "word_count": len(cleaned_t.split()),
                })

        if not candidates:
            return None

        candidates.sort(key=lambda c: self._name_candidate_score(c, image_height), reverse=True)
        return candidates[0]["cleaned_text"]

    def _debug_dump_name_candidates(self, all_blocks, reliable_blocks, image_height):

        reliable_ids = {id(b) for b in reliable_blocks}
        print("\n" + "=" * 70)
        print("DEBUG: per-block OCR read (dropped by MIN_CONFIDENCE marked *)")
        print("=" * 70)
        for b in sorted(all_blocks, key=lambda x: -x["height"]):
            dropped = "  [DROPPED - low confidence]" if id(b) not in reliable_ids else ""
            aspect = (b["width"] / b["height"]) if b["height"] else 0
            print(f"  conf={b['conf']:.2f}  h={b['height']:6.1f}  w={b['width']:6.1f}  "
                  f"aspect={aspect:5.1f}  text={b['text']!r}{dropped}")

        print("-" * 70)
        print("DEBUG: name candidates after exclusion + merge, with score")
        print("-" * 70)
        merged = self._group_into_lines(reliable_blocks, y_tolerance=10)
        scored = []
        for m in merged:
            raw_t = m["text"]
            if self._is_excluded(raw_t):
                continue
            cleaned_t = re.sub(r"^[^\w\s]+|[^\w\s]+$", "", raw_t).strip()
            if len(cleaned_t) > 2 and not cleaned_t.isdigit():
                c = {
                    "cleaned_text": cleaned_t,
                    "height": m["max_height"],
                    "width": m.get("span_width", 0),
                    "y_top": min(b["y_top"] for b in m["blocks"]),
                    "word_count": len(cleaned_t.split()),
                }
                scored.append((self._name_candidate_score(c, image_height), c))
        for sc, c in sorted(scored, key=lambda x: -x[0]):
            print(f"  score={sc:7.2f}  h={c['height']:6.1f}  w={c['width']:6.1f}  text={c['cleaned_text']!r}")
        print("=" * 70 + "\n")

    _MFG_KEYWORD_LINE = re.compile(
        r"\b(?:MANUFACTURED|MFG|MARKETED|MFD|MKT)\b\.?\s*(?:IN\s+INDIA\s+)?(?:BY)?\s*:?\s*",
        re.IGNORECASE
    )
    _CORP_SUFFIX = re.compile(
        r"([A-Za-z0-9\s\.\&\-]{3,60}?\b(?:PVT\.?\s*LTD\.?|LTD\.?|LIMITED|LABORATORIES|LABS|PHARMA|PHARMACEUTICALS)\b)",
        re.IGNORECASE
    )

    def _extract_mfg_name(self, lines: List[Dict[str, Any]], blocks: List[Dict[str, Any]]) -> Optional[str]:

        for line in lines:
            m = self._MFG_KEYWORD_LINE.search(line["text"])
            if m:
                remainder = line["text"][m.end():].strip(" :.-,()")
                if remainder:
                    return self._clean_mfg_candidate(remainder)

        for b in blocks:
            match = self._CORP_SUFFIX.search(b["text"])
            if match:
                return self._clean_mfg_candidate(match.group(1).strip())

        for b in blocks:
            words = b["text"].split()
            for idx, w in enumerate(words):
                if self._is_corp_word(w):
                    start = max(0, idx - 4)
                    return self._clean_mfg_candidate(" ".join(words[start:idx + 1]))

        return None

    @staticmethod
    def _clean_mfg_candidate(candidate: str) -> str:
        candidate = re.sub(
            r"^(?:MANUFACTURED|MFG|MARKETED|MFD|MKT)\s*(?:IN\s+INDIA\s+)?(?:BY)?\s*:?\s*",
            "", candidate, flags=re.I
        )
        words = candidate.split()
        valid_words = [w for w in words if len(w) > 1 or w.isupper()]
        return " ".join(valid_words).strip(" :.-,()")

    _BATCH_KEY = re.compile(r"\b(?:B\.?\s*NO\.?|BATCH|LOT|B\.N\.)\b", re.IGNORECASE)
    _MFG_KEY = re.compile(r"\b(?:MFG|MFD|MFR)\b", re.IGNORECASE)
    _EXP_KEY = re.compile(r"\b(?:EXP|EXPIRY)\b", re.IGNORECASE)

    _DATE_VAL_PATTERN = re.compile(r"([A-Z0-9]{3}[\.\-/][0-9]{2,4}|[0-9]{2}[\.\-/][0-9]{2,4})", re.IGNORECASE)
    _BATCH_VAL_PATTERN = re.compile(r"([A-Z0-9\-/]{4,15})", re.IGNORECASE)
    _NOISE_CUTOFF = re.compile(r"(?:MAX|RETAIL|PRICE|MRP|RS|MFG|EXP).*", re.IGNORECASE)

    def _extract_batch_and_dates(self, lines: List[Dict[str, Any]]):
        batch_number = None
        mfg_date = None
        exp_date = None

        for i, line in enumerate(lines):
            t = line["text"]

            if not batch_number:
                match_k = self._BATCH_KEY.search(t)
                if match_k:
                    after_key = self._NOISE_CUTOFF.sub("", t[match_k.end():])
                    match_v = self._BATCH_VAL_PATTERN.search(after_key)
                    if match_v:
                        batch_number = match_v.group(1).strip(" :.-_")
                    elif i + 1 < len(lines):
                        next_t = self._NOISE_CUTOFF.sub("", lines[i + 1]["text"])
                        match_v = self._BATCH_VAL_PATTERN.search(next_t)
                        if match_v:
                            batch_number = match_v.group(1).strip(" :.-_")

            if not mfg_date:
                match_k = self._MFG_KEY.search(t)
                if match_k:
                    after_key = t[match_k.end():]
                    match_v = self._DATE_VAL_PATTERN.search(after_key)
                    if match_v:
                        mfg_date = self._clean_date_string(match_v.group(1))
                    elif i + 1 < len(lines):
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


def extract_medicine_info(input_source: Union[str, bytes, np.ndarray], debug: bool = False) -> Dict[str, Any]:
    return _engine.process_image(input_source, debug=debug)