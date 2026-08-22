import cv2
import re
import os
import statistics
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

            project_root = Path(__file__).resolve().parents[2]
            data_dir = project_root / "data"

            # RxNorm-derived: strong GENERIC/chemical-name coverage, but not a
            # brand-name source (India-market OTC brands are largely absent
            # from RxNorm). Used to validate composition, and as a secondary
            # signal for brand candidates (fires rarely, but never hurts).
            cls._instance.drug_dict = []
            cls._instance.drug_dict_path = data_dir / "drug_dictionary.txt"
            if cls._instance.drug_dict_path.exists():
                with open(cls._instance.drug_dict_path, "r", encoding="utf-8") as f:
                    cls._instance.drug_dict = [line.strip() for line in f if line.strip()]

            # Separate, initially-empty, self-growing BRAND-name whitelist.
            # RxNorm won't cover this, so instead of hand-maintaining a list,
            # `register_confirmed_brand()` appends to it every time a human
            # confirms/corrects a drug_name downstream — additive-only, so it
            # can only ever improve future matches, never wrongly exclude one.
            cls._instance.brand_dict = []
            cls._instance.brand_dict_path = data_dir / "brand_dictionary.txt"
            if cls._instance.brand_dict_path.exists():
                with open(cls._instance.brand_dict_path, "r", encoding="utf-8") as f:
                    cls._instance.brand_dict = [line.strip() for line in f if line.strip()]

        return cls._instance

    def register_confirmed_brand(self, name: str) -> None:
        """
        Call this from your review/correction UI whenever a human confirms
        or corrects the brand name for a pack. Grows brand_dict.txt on disk
        so future runs recognize it immediately — the additive counterpart
        to the old approach of growing an exclude-keyword list.
        """
        if not name:
            return
        clean = name.strip().upper()
        if not clean or clean in self.brand_dict:
            return
        self.brand_dict.append(clean)
        self.brand_dict_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.brand_dict_path, "a", encoding="utf-8") as f:
            f.write(clean + "\n")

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
    def _crop_from_box(image: Optional[np.ndarray], box) -> Optional[np.ndarray]:
        """Axis-aligned crop of an OCR quad box, clipped to image bounds."""
        if image is None or box is None:
            return None
        h_img, w_img = image.shape[:2]
        try:
            xs = [pt[0] for pt in box]
            ys = [pt[1] for pt in box]
        except (TypeError, IndexError):
            return None
        x0, x1 = int(max(min(xs), 0)), int(min(max(xs), w_img))
        y0, y1 = int(max(min(ys), 0)), int(min(max(ys), h_img))
        if x1 - x0 < 3 or y1 - y0 < 3:
            return None
        return image[y0:y1, x0:x1]

    @classmethod
    def _block_visual_features(cls, image: Optional[np.ndarray], box) -> Optional[tuple]:
        """
        Cheap, model-free proxies for text prominence, computed directly from
        the OCR box crop (no separate detector needed):
          - ink_ratio: foreground pixel density after Otsu threshold. For the
            same font/height, bolder strokes fill more of the box.
          - saturation: mean HSV saturation. Plain body text is near-greyscale
            (black on white); brand names/logos are often printed in accent
            colors, which shows up as elevated saturation.
        """
        crop = cls._crop_from_box(image, box)
        if crop is None or crop.size == 0:
            return None
        try:
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            ink_ratio = float(np.count_nonzero(binary)) / binary.size
            hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
            saturation = float(np.mean(hsv[:, :, 1]))
            return ink_ratio, saturation
        except cv2.error:
            return None

    @staticmethod
    def _assign_prominence_scores(image: Optional[np.ndarray], blocks: List[Dict[str, Any]]) -> None:
        """
        In-place: attaches a 'prominence' multiplier (>=1.0) to every block,
        based on how bold/colored it is *relative to the rest of this image*.
        Using per-image relative stats (not fixed thresholds) makes this robust
        across different fonts, cameras, and lighting rather than needing a
        trained model.
        """
        for b in blocks:
            feats = MedicineOCREngine._block_visual_features(image, b.get("box"))
            b["ink_ratio"], b["saturation"] = feats if feats else (None, None)

        ink_vals = [b["ink_ratio"] for b in blocks if b["ink_ratio"] is not None]
        sat_vals = [b["saturation"] for b in blocks if b["saturation"] is not None]
        ink_med = statistics.median(ink_vals) if ink_vals else 0.0
        ink_std = statistics.pstdev(ink_vals) if len(ink_vals) > 1 else 0.0
        sat_med = statistics.median(sat_vals) if sat_vals else 0.0
        sat_std = statistics.pstdev(sat_vals) if len(sat_vals) > 1 else 0.0

        for b in blocks:
            prom = 1.0
            if b["ink_ratio"] is not None and ink_std > 1e-6:
                z = (b["ink_ratio"] - ink_med) / ink_std
                prom += max(0.0, min(z, 3.0)) * 0.15
            if b["saturation"] is not None and sat_std > 1e-6:
                z = (b["saturation"] - sat_med) / sat_std
                prom += max(0.0, min(z, 3.0)) * 0.20
            b["prominence"] = min(prom, 1.8)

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
                "drug_name": None, "generic_name": None, "composition": [],
                "mfg_name": None,
                "batch_number": None, "mfg_date": None, "exp_date": None,
                "confidence": {
                    "drug_name": 0.0, "generic_name": 0.0, "mfg_name": 0.0,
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
                "box": box,
                "height": true_h,
                "width": true_w,
                "y_center": y_center,
                "y_top": min(ys),
                "x_left": x_left,
                "conf": float(conf) if conf is not None else 1.0,
            })

        self._assign_prominence_scores(image, blocks)

        reliable_blocks = [b for b in blocks if b["conf"] >= self.MIN_CONFIDENCE] or blocks
        lines = self._group_into_lines(reliable_blocks)

        drug_name = self._extract_drug_name(raw_lines, reliable_blocks, image_height)
        composition = self._extract_composition(raw_lines, reliable_blocks)
        generic_name = self._format_composition(composition)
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

        generic_conf = (
            round(sum(c["confidence"] for c in composition) / len(composition), 2)
            if composition else 0.0
        )
        confidence = {
            "drug_name": self._get_field_conf(drug_name, reliable_blocks),
            "generic_name": generic_conf,
            "mfg_name": self._get_field_conf(mfg_name, reliable_blocks),
            "batch_number": self._get_field_conf(batch_number, reliable_blocks),
            "mfg_date": self._get_field_conf(mfg_date, reliable_blocks),
            "exp_date": self._get_field_conf(exp_date, reliable_blocks)
        }

        return {
            "drug_name": drug_name,
            "generic_name": generic_name,
            "composition": composition,
            "mfg_name": mfg_name,
            "batch_number": batch_number,
            "mfg_date": mfg_date,
            "exp_date": exp_date,
            "confidence": confidence,
            "raw_text": raw_lines
        }

    # Kept intentionally small: these are structural/unambiguous — a line that
    # is a batch code, license number, price, or legal boilerplate can never
    # legitimately be the drug name. Dosage-form words (TAB, TABS, SYRUP...)
    # and "LABEL: value" style noise are NOT enumerated here — they're an
    # open-ended, ever-growing set, so they're handled generically as soft
    # score demotions in `_name_candidate_score` instead (see
    # `_is_dosage_form_phrase` / `_looks_like_label_value`).
    _EXCLUDE_KEYWORDS = re.compile(
        r"\b(?:SCHEDULE|WARNING|PRESCRIPTION|STORE|KEEP|CAUTION|INCLUSIVE|"
        r"TAXES|PRICE|RETAIL|RS|MRP|B\.?NO|BATCH|LOT|MFG|MFD|MFR|EXP|EXPIRY|LIC|NET|WT|QTY)\b",
        re.IGNORECASE
    )
    _EXCLUDE_SUBSTRINGS = [
        "SCHEDULE", "WARNING", "PRESCRIPTION", "STORE", "CAUTION",
        "INCLUSIVE", "TAXES", "PRICE", "RETAIL", "MRP", "BATCH",
        "LOT", "MFG", "MFD", "MFR", "EXPIRY", "LIC",
    ]

    # Closed, bounded vocabulary (pharma has a few dozen dosage forms total,
    # unlike the open-ended set of possible junk phrases). Used only as a
    # soft demotion, never a hard exclude, so a line like "Olfast Tablets"
    # can still fall back to being picked if nothing better exists.
    _DOSAGE_FORM_TERMS = {
        "TABLET", "TABLETS", "TAB", "TABS", "CAPSULE", "CAPSULES", "CAP", "CAPS",
        "SYRUP", "SUSPENSION", "INJECTION", "INJECTABLE", "DROPS", "DROP", "GEL",
        "CREAM", "OINTMENT", "LOTION", "POWDER", "SACHET", "SACHETS", "SPRAY",
        "SOLUTION", "DISPERSIBLE", "ORALLY", "DISINTEGRATING", "CHEWABLE",
        "EFFERVESCENT", "LOZENGE", "LOZENGES", "PATCH", "INHALER",
        "SUPPOSITORY", "ORAL", "DISSOLVING", "SUBLINGUAL", "EXTENDED",
        "RELEASE", "MODIFIED", "IMMEDIATE", "DELAYED", "ENTERIC", "COATED",
        "CONTAINS", "EACH",
    }

    # Generic structural pattern for "LABEL: value" style lines (batch/mfg/
    # exp/lic/price and any *new* label we haven't seen before) — catches the
    # shape of the noise rather than needing every label spelled out.
    _LABEL_VALUE_RE = re.compile(r"^[A-Z]{2,8}[\.\:\-]\s*[\d₹A-Z]")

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

    @classmethod
    def _is_dosage_form_phrase(cls, text: str) -> bool:
        words = re.findall(r"[A-Za-z]+", text.upper())
        if not words:
            return False
        hits = sum(1 for w in words if w in cls._DOSAGE_FORM_TERMS)
        return (hits / len(words)) >= 0.5

    @classmethod
    def _looks_like_label_value(cls, text: str) -> bool:
        return bool(cls._LABEL_VALUE_RE.match(text.strip().upper()))

    def _drug_dict_score(self, text: str) -> float:
        """
        Whitelist signal: does this candidate fuzzy-match a *known* drug name?
        Checks two sources:
          - brand_dict: your own confirmed brand names (grows over time via
            register_confirmed_brand) — weighted highest since it's curated,
            market-specific data.
          - drug_dict: RxNorm generic/chemical names — good for generic-label
            packs and for compositions, weaker signal for brand names since
            RxNorm doesn't cover most non-US brands.
        This is the generalizable replacement for growing the exclude-keyword
        list — instead of enumerating every possible junk phrase, we
        positively recognize real drug names and let everything else fall
        away by comparison.
        """
        if not text:
            return 0.0
        best = 0.0
        if getattr(self, "brand_dict", None):
            match = process.extractOne(text, self.brand_dict, scorer=fuzz.token_set_ratio, score_cutoff=70)
            if match:
                best = max(best, match[1] / 100.0)
        if getattr(self, "drug_dict", None):
            match = process.extractOne(text, self.drug_dict, scorer=fuzz.token_set_ratio, score_cutoff=70)
            if match:
                best = max(best, 0.7 * (match[1] / 100.0))
        return best

    def _name_candidate_score(self, c: Dict[str, Any], image_height: int) -> float:
        text = c["cleaned_text"]
        s = c["height"]
        if image_height and c["y_top"] < image_height * 0.4:
            s *= 1.3
        digit_ratio = sum(ch.isdigit() for ch in text) / len(text)
        if digit_ratio > 0.3:
            s *= 0.5
        if re.fullmatch(r"[A-Z0-9\s\-]+", text) and len(text) <= 4:
            s *= 0.3
        if c["word_count"] > 4:
            s *= 0.25
        elif c["word_count"] > 2:
            s *= 0.7
        if len(text) > 20:
            s *= 0.4
        if c["height"] > 0:
            aspect_ratio = c["width"] / c["height"]
            if aspect_ratio > 12:
                s *= 0.25
            elif aspect_ratio > 7:
                s *= 0.6

        dict_score = c.get("dict_score", 0.0)
        # Positive whitelist boost: a real known drug name should dominate
        # over pure geometry (this is what lets "Olfast" beat a
        # bigger/higher "Dissolving Tablets" line).
        s *= (1.0 + 2.5 * dict_score)

        # Visual prominence: bold/colored text (relative to the rest of this
        # image) is more likely to be the product name than body text.
        s *= c.get("prominence", 1.0)

        # Soft demotion, not a hard drop — a dosage-form phrase can still win
        # if nothing better is on the pack, but a known drug name always
        # outranks it.
        if dict_score < 0.5 and self._is_dosage_form_phrase(text):
            s *= 0.15

        if self._looks_like_label_value(text):
            s *= 0.1

        return s

    def _extract_drug_name(
        self, raw_lines: List[str], blocks: List[Dict[str, Any]], image_height: int
    ) -> Optional[str]:
        """
        Brand/product name on the pack. This is a layout + whitelist problem,
        not a chemistry problem, so scispaCy's CHEMICAL entities are NOT used
        to short-circuit here (a brand like "Olfast" is correctly *not* a
        chemical entity — see `_extract_composition` for the generic-name
        side of this). Instead, every candidate line is scored on:
          - geometry (size/position, as before)
          - drug_dict whitelist match (does this look like a known drug name?)
          - visual prominence (bold/colored relative to the rest of the pack)
          - soft demotion for dosage-form phrases and label:value noise
        """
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
                prominence = max((b.get("prominence", 1.0) for b in m["blocks"]), default=1.0)
                candidates.append({
                    "cleaned_text": cleaned_t,
                    "height": m["max_height"],
                    "width": m.get("span_width", 0),
                    "y_top": min(b["y_top"] for b in m["blocks"]),
                    "word_count": len(cleaned_t.split()),
                    "conf": avg_conf,
                    "dict_score": self._drug_dict_score(cleaned_t),
                    "prominence": prominence,
                })

        if not candidates:
            return None

        candidates.sort(key=lambda c: self._name_candidate_score(c, image_height), reverse=True)
        top = candidates[0]
        return self._refine_name(top["cleaned_text"], raw_lines, conf=top["conf"])

    _STRENGTH_RE = re.compile(r"\d+(?:\.\d+)?\s?(?:MG|MCG|G|ML|%|IU)\b", re.IGNORECASE)

    def _extract_composition(
        self, raw_lines: List[str], blocks: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        The actual chemical/generic ingredient(s), as opposed to the brand
        name — e.g. "Olmesartan Medoxomil 20mg" rather than "Olfast". Pulls
        EVERY scispaCy CHEMICAL entity (not just the first), so combination
        drugs with multiple actives are captured, and pairs each with a
        strength value if one appears right after it in the text.

        If scispaCy finds nothing (model unavailable, or noisy OCR trips up
        the NER), falls back to fuzzy-matching raw OCR lines directly against
        drug_dict — a high score_cutoff keeps this conservative, but it's a
        useful safety net since drug_dict's RxNorm generics are exactly the
        kind of text this fallback needs to recognize.
        """
        composition = []
        seen = set()

        if self.nlp_chem:
            full_text = " ".join(raw_lines)
            doc = self.nlp_chem(full_text)
            for ent in doc.ents:
                if ent.label_ != "CHEMICAL":
                    continue
                name = ent.text.strip()
                key = name.upper()
                if len(name) < 3 or key in seen:
                    continue
                seen.add(key)

                window = full_text[ent.end_char: ent.end_char + 20]
                strength_match = self._STRENGTH_RE.search(window)
                strength = strength_match.group(0).upper().replace(" ", "") if strength_match else None
                composition.append({
                    "name": name,
                    "strength": strength,
                    "confidence": self._get_field_conf(name, blocks),
                    "source": "scispacy",
                })

        if not composition and getattr(self, "drug_dict", None):
            for line in raw_lines:
                cleaned = re.sub(r"^[^\w\s]+|[^\w\s]+$", "", line).strip()
                if len(cleaned) < 4 or self._is_excluded(cleaned) or self._looks_mashed(cleaned):
                    continue
                match = process.extractOne(cleaned, self.drug_dict, scorer=fuzz.token_set_ratio, score_cutoff=85)
                if not match:
                    continue
                key = match[0].upper()
                if key in seen:
                    continue
                seen.add(key)
                strength_match = self._STRENGTH_RE.search(line)
                strength = strength_match.group(0).upper().replace(" ", "") if strength_match else None
                composition.append({
                    "name": match[0],
                    "strength": strength,
                    "confidence": self._get_field_conf(cleaned, blocks),
                    "source": "drug_dict_fallback",
                })

        return composition

    @staticmethod
    def _format_composition(composition: List[Dict[str, Any]]) -> Optional[str]:
        if not composition:
            return None
        parts = []
        for c in composition:
            parts.append(f"{c['name']} {c['strength']}" if c["strength"] else c["name"])
        return " + ".join(parts)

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