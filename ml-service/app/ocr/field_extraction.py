import logging
import os
import re
import statistics
import time
from pathlib import Path
from typing import Any, ClassVar

import cv2
import dateparser
import numpy as np
from rapidfuzz import fuzz, process
from rapidocr_onnxruntime import RapidOCR

try:
    import spacy
except ImportError:
    spacy = None

logger = logging.getLogger("aushadhcheck.ml.ocr")

# Wall-clock budget for one read, retry passes included. Must stay below the
# endpoint's OCR_TIMEOUT_SECONDS (55) so a slow host returns what it has read
# instead of timing out: the user fills any gap on the confirm screen (I4).
# Locally the hardest sample takes ~9 s, so this only bites on slow hosts.
OCR_TIME_BUDGET_SECONDS = float(os.environ.get("OCR_TIME_BUDGET_SECONDS", "50"))


def make_rapidocr() -> RapidOCR:
    """Build RapidOCR, honouring OCR_THREADS (unset = library default, all cores).

    Set to 1 in the Docker image: under a fractional-CPU quota, a thread per
    visible core makes a 1 s read take minutes.
    """
    threads = int(os.environ.get("OCR_THREADS", "-1"))
    if threads < 1:
        return RapidOCR()
    cv2.setNumThreads(threads)
    return RapidOCR(intra_op_num_threads=threads, inter_op_num_threads=1)


def preprocess_foil_strip(image: np.ndarray) -> np.ndarray:
    """Enhanced preprocessing pipeline for medicine blister packs.

    Handles specular metallic glare via inpainting, adaptive contrast (CLAHE),
    and morphological closing for dot-matrix text restoration.
    """
    if image is None or image.size == 0:
        return image

    # 1. Specular Glare Isolation & Inpainting
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    l_channel, a_channel, b_channel = cv2.split(lab)

    # Detect specular highlight areas on shiny metallic foil
    _, glare_mask = cv2.threshold(l_channel, 225, 255, cv2.THRESH_BINARY)
    glare_ratio = np.count_nonzero(glare_mask) / glare_mask.size

    # Inpaint only if glare is localized (< 15% of image)
    if 0.001 < glare_ratio < 0.15:
        inpainted_bgr = cv2.inpaint(image, glare_mask, inpaintRadius=3, flags=cv2.INPAINT_TELEA)
        lab = cv2.cvtColor(inpainted_bgr, cv2.COLOR_BGR2LAB)
        l_channel, a_channel, b_channel = cv2.split(lab)

    # 2. CLAHE (Contrast Limited Adaptive Histogram Equalization)
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
    l_enhanced = clahe.apply(l_channel)

    enhanced_lab = cv2.merge([l_enhanced, a_channel, b_channel])
    enhanced_bgr = cv2.cvtColor(enhanced_lab, cv2.COLOR_LAB2BGR)

    # 3. Dot-Matrix Text Restoration via Morphological Closing
    gray = cv2.cvtColor(enhanced_bgr, cv2.COLOR_BGR2GRAY)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
    closed_gray = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel)

    return cv2.cvtColor(closed_gray, cv2.COLOR_GRAY2BGR)


class MedicineOCREngine:
    _instance = None
    _CORP_TOKENS: ClassVar[list[str]] = [
        "LTD",
        "LIMITED",
        "LABORATORIES",
        "LABS",
        "PHARMA",
        "PHARMACEUTICALS",
        "PVT",
        "INC",
        "CO",
    ]
    _COMMON_NAME_WORDS: ClassVar[set[str]] = {
        "CAUTION",
        "COMPOSITION",
        "CONTAINS",
        "DOSAGE",
        "EXPIRY",
        "FORMULATION",
        "KEEP",
        "MEDICINE",
        "STORAGE",
        "TABLET",
        "TABLETS",
        "TO",
        "BY",
        "FROM",
        "WARNING",
    }

    MIN_CONFIDENCE = 0.45

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance.ocr = make_rapidocr()

            if spacy is not None:
                try:
                    cls._instance.nlp_chem = spacy.load("en_ner_bc5cdr_md")
                except Exception:
                    cls._instance.nlp_chem = None

                try:
                    cls._instance.nlp_gen = spacy.load("en_core_web_sm")
                except Exception:
                    cls._instance.nlp_gen = None
            else:
                cls._instance.nlp_chem = None
                cls._instance.nlp_gen = None

            project_root = Path(__file__).resolve().parents[2]
            data_dir = project_root / "data"

            cls._instance.drug_dict = []
            cls._instance.drug_dict_path = data_dir / "drug_dictionary.txt"
            if cls._instance.drug_dict_path.exists():
                with cls._instance.drug_dict_path.open(encoding="utf-8") as f:
                    cls._instance.drug_dict = [line.strip() for line in f if line.strip()]

            cls._instance.mfg_dict = []
            mfg_dict_path = data_dir / "manufacturer_dictionary.txt"
            if mfg_dict_path.exists():
                with mfg_dict_path.open(encoding="utf-8") as f:
                    cls._instance.mfg_dict = [line.strip() for line in f if line.strip()]

            cls._instance.brand_dict = []
            cls._instance.brand_dict_path = data_dir / "brand_dictionary.txt"
            if cls._instance.brand_dict_path.exists():
                with cls._instance.brand_dict_path.open(encoding="utf-8") as f:
                    cls._instance.brand_dict = [line.strip() for line in f if line.strip()]

        return cls._instance

    def register_confirmed_brand(self, name: str) -> None:
        if not name:
            return
        clean = name.strip().upper()
        if not clean or clean in self.brand_dict:
            return
        self.brand_dict.append(clean)
        self.brand_dict_path.parent.mkdir(parents=True, exist_ok=True)
        with self.brand_dict_path.open("a", encoding="utf-8") as f:
            f.write(clean + "\n")

    @classmethod
    def _declump_text(cls, text: str) -> str:
        text = re.sub(
            r"(?i)\b(MFG|MFD|EXP|BATCH|B\.?NO|MRP)[\.\-:]?([0-9A-Z])",
            r"\1 \2",
            text,
        )
        text = re.sub(r"(?i)(PVT|LTD|LIMITED|LABS|LABORATORIES|PHARMA)", r" \1 ", text)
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
    def _clean_date_string(cls, val: str) -> str | None:
        val = val.upper().strip(" :.-_")
        month_names = (
            "JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|AUGUST|"
            "SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER|JAN|FEB|MAR|APR|JUN|"
            "JUL|AUG|SEP|OCT|NOV|DEC"
        )
        month_year = re.compile(
            rf"^(?:(?:0?[1-9]|1[0-2])[./ -](?:\d{{2}}|\d{{4}})|"
            rf"(?:\d{{2}}|\d{{4}})[./ -](?:0?[1-9]|1[0-2])|"
            rf"(?:{month_names})[./ -](?:\d{{2}}|\d{{4}}))$",
            re.IGNORECASE,
        )
        day_month_year = re.compile(
            rf"^(?:\d{{1,2}}[./ -])?(?:(?:0?[1-9]|1[0-2])[./ -](?:\d{{2}}|\d{{4}})|"
            rf"(?:{month_names})[./ -](?:\d{{2}}|\d{{4}}))$",
            re.IGNORECASE,
        )
        if not month_year.fullmatch(val) and not day_month_year.fullmatch(val):
            return None

        numeric_year = re.search(r"(?:^|[./ -])(\d{2}|\d{4})$", val)
        if numeric_year and len(numeric_year.group(1)) == 2:
            val = f"{val[: numeric_year.start(1)]}20{numeric_year.group(1)}"

        parsed = dateparser.parse(val, settings={"PREFER_DAY_OF_MONTH": "first"})
        return parsed.strftime("%m/%Y") if parsed else None

    @staticmethod
    def _parse_month_year(date_str: str | None):
        if not date_str:
            return None
        dt = dateparser.parse(date_str, settings={"PREFER_DAY_OF_MONTH": "first"})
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
    def _crop_from_box(image: np.ndarray | None, box) -> np.ndarray | None:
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
    def _block_visual_features(cls, image: np.ndarray | None, box) -> tuple | None:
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
    def _assign_prominence_scores(image: np.ndarray | None, blocks: list[dict[str, Any]]) -> None:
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
    def _is_vertical_text(box: Any, text: str) -> bool:
        try:
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
        except (TypeError, IndexError, ValueError):
            return False
        width, height = max(xs) - min(xs), max(ys) - min(ys)
        return len(text.strip()) >= 3 and height > width * 1.5

    @staticmethod
    def _group_into_lines(
        blocks: list[dict[str, Any]], y_tolerance: float | None = None
    ) -> list[dict[str, Any]]:
        if not blocks:
            return []
        if y_tolerance is None:
            heights = [b["height"] for b in blocks if b.get("height")]
            median_h = statistics.median(heights) if heights else 12.0
            y_tolerance = max(6.0, min(median_h * 0.6, 20.0))

        grouped: list[dict[str, Any]] = []
        for vertical in (False, True):
            side = [b for b in blocks if bool(b.get("vertical")) is vertical]
            if not side:
                continue

            across = "x_center" if vertical else "y_center"
            start = "y_min" if vertical else "x_min"
            extent = "aabb_h" if vertical else "aabb_w"
            max_gap = max(y_tolerance * 4, 40.0)

            ordered = sorted(side, key=lambda b: (b.get(across, 0.0), b.get(start, 0.0)))
            lines: list[list[dict[str, Any]]] = []
            for b in ordered:
                if lines:
                    prev = lines[-1][-1]
                    same_axis = abs(prev.get(across, 0.0) - b.get(across, 0.0)) <= y_tolerance
                    gap = b.get(start, 0.0) - (prev.get(start, 0.0) + prev.get(extent, 0.0))
                    if same_axis and gap <= max_gap:
                        lines[-1].append(b)
                        continue
                lines.append([b])

            for line in lines:
                line_sorted = sorted(line, key=lambda b: b.get(start, 0.0))
                text = " ".join(b["text"] for b in line_sorted)
                first, last = line_sorted[0], line_sorted[-1]
                if vertical:
                    span_width = (last["y_center"] - first["y_center"]) + last.get("width", 0)
                else:
                    span_width = (last["x_left"] + last.get("width", 0)) - first["x_left"]
                grouped.append(
                    {
                        "text": text,
                        "blocks": line_sorted,
                        "y_center": sum(b["y_center"] for b in line_sorted) / len(line_sorted),
                        "max_height": max(b["height"] for b in line_sorted),
                        "span_width": span_width,
                        "vertical": vertical,
                    }
                )

        grouped.sort(key=lambda g: g["y_center"])
        return grouped

    def _get_field_conf(self, val: str | None, blocks: list[dict[str, Any]]) -> float:
        if not val or not blocks:
            return 0.0
        val_clean = re.sub(r"\W+", "", val).upper()
        matched_confs = []
        for b in blocks:
            b_clean = re.sub(r"\W+", "", b["text"]).upper()
            if (
                val_clean in b_clean
                or b_clean in val_clean
                or fuzz.partial_ratio(val_clean, b_clean) > 70
            ):
                matched_confs.append(b["conf"])
        if matched_confs:
            return round(float(sum(matched_confs) / len(matched_confs)), 2)
        return 0.85

    @staticmethod
    def _best_dict_match(
        candidate: str,
        choices: list[str],
        scorer,
        score_cutoff: float,
        margin: float = 8.0,
    ):
        if not candidate or not choices:
            return None
        results = process.extract(candidate, choices, scorer=scorer, limit=2)
        if not results:
            return None
        top = results[0]
        if top[1] < score_cutoff:
            return None
        if len(results) > 1:
            second = results[1]
            if top[0].upper() != second[0].upper() and (top[1] - second[1]) < margin:
                return None
        return top

    def _reconcile_with_raw_lines(self, candidate: str, raw_lines: list[str], conf: float) -> str:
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
            if score > best_raw_score and score >= 75 and not self._looks_mashed(cleaned):
                best_raw_score = score
                best_raw_match = cleaned

        if best_raw_match and (best_raw_score >= 78 or conf < 0.85):
            return best_raw_match
        return candidate

    def _refine_name(self, candidate: str | None, raw_lines: list[str], conf: float) -> str | None:
        if not candidate:
            return None
        return self._reconcile_with_raw_lines(candidate, raw_lines, conf)

    def process_image(
        self,
        input_source: str | bytes | np.ndarray,
        # Accepted so the module-level wrapper's signature stays stable; this
        # implementation has no debug output to switch on.
        debug: bool = False,  # noqa: ARG002
        _allow_rotation: bool = True,
    ) -> dict[str, Any]:
        started = time.monotonic()
        if isinstance(input_source, str):
            image = cv2.imread(input_source)
            if image is None:
                raise ValueError(f"Could not read image: {input_source}")
        elif isinstance(input_source, bytes):
            image = cv2.imdecode(np.frombuffer(input_source, np.uint8), cv2.IMREAD_COLOR)
        else:
            image = input_source

        image_height = image.shape[0] if image is not None else 0

        # The first pass reads the ORIGINAL image.
        #
        # `preprocess_foil_strip` used to run here, on every photo. Measured over
        # the 12-photo baseline that cost 20 points — 76.7% down to 56.7% — and
        # took batch_number from zero wrong answers to four. Glare inpainting,
        # CLAHE and morphological closing rescue a genuinely bad foil strip, but
        # applied to a photo that was already legible they distort text the
        # reader would otherwise have got right.
        #
        # It stays in `_RETRY_PASSES`, which is the correct place for it: run
        # only when a field actually came back empty, so a strip that needs the
        # help gets it and one that does not pays nothing.
        ocr_output, _ = self.ocr(image)

        if not ocr_output:
            return {
                "drug_name": None,
                "generic_name": None,
                "composition": [],
                "mfg_name": None,
                "batch_number": None,
                "mfg_date": None,
                "exp_date": None,
                "confidence": {
                    "drug_name": 0.0,
                    "generic_name": 0.0,
                    "mfg_name": 0.0,
                    "batch_number": 0.0,
                    "mfg_date": 0.0,
                    "exp_date": 0.0,
                },
                "raw_text": [],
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

            blocks.append(
                {
                    "text": t,
                    "box": box,
                    "height": true_h,
                    "width": true_w,
                    "y_center": y_center,
                    "y_top": min(ys),
                    "x_left": x_left,
                    "x_center": sum(xs) / len(xs),
                    "vertical": self._is_vertical_text(box, t),
                    "aabb_w": max(xs) - min(xs),
                    "aabb_h": max(ys) - min(ys),
                    "x_min": min(xs),
                    "y_min": min(ys),
                    "conf": float(conf) if conf is not None else 1.0,
                }
            )

        # Prominence is measured on the same image the reader saw, so the box
        # geometry and the pixels agree.
        self._assign_prominence_scores(image, blocks)

        reliable_blocks = [b for b in blocks if b["conf"] >= self.MIN_CONFIDENCE] or blocks
        lines = self._group_into_lines(reliable_blocks)

        composition = self._extract_composition(raw_lines, reliable_blocks)
        generic_name = self._format_composition(composition)
        composition_names = [c["name"] for c in composition]
        drug_name = self._extract_drug_name(
            raw_lines, reliable_blocks, image_height, composition_names
        )
        mfg_name = self._extract_mfg_name(lines, reliable_blocks, raw_lines)
        batch_number, mfg_date, exp_date = self._extract_batch_and_dates(lines)

        exp_date_derived, exp_date_basis = (
            (None, None) if exp_date else self._derive_expiry(lines, mfg_date)
        )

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
            if composition
            else 0.0
        )
        confidence = {
            "drug_name": self._get_field_conf(drug_name, reliable_blocks),
            "generic_name": generic_conf,
            "mfg_name": self._get_field_conf(mfg_name, reliable_blocks),
            "batch_number": self._get_field_conf(batch_number, reliable_blocks),
            "mfg_date": self._get_field_conf(mfg_date, reliable_blocks),
            "exp_date": self._get_field_conf(exp_date, reliable_blocks),
        }

        try:
            from app.anomaly.text_validation import measure_alignment

            packaging_evidence = measure_alignment(lines)
        except Exception:
            packaging_evidence = {"skewSpreadDegrees": None, "linesMeasured": 0}

        try:
            from app.anomaly.logo_geometry import measure_logo

            packaging_evidence.update(measure_logo(image, mfg_name))
        except Exception:
            packaging_evidence.setdefault("logoMatchRatio", None)
            packaging_evidence.setdefault("logoBrand", None)
            packaging_evidence.setdefault("referencesAvailable", 0)

        result = {
            "drug_name": drug_name,
            "generic_name": generic_name,
            "composition": composition,
            "mfg_name": mfg_name,
            "batch_number": batch_number,
            "mfg_date": mfg_date,
            "exp_date": exp_date,
            "exp_date_derived": exp_date_derived,
            "exp_date_basis": exp_date_basis,
            "confidence": confidence,
            "raw_text": raw_lines,
            "packaging_evidence": packaging_evidence,
        }

        if _allow_rotation:
            result = self._fill_from_rotations(image, result, started)
        return result

    _ROTATION_FIELDS = ("batch_number", "mfg_date", "exp_date")

    _RETRY_PASSES: ClassVar[list[Any]] = [
        lambda img: cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE),
        lambda img: cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE),
        preprocess_foil_strip,
    ]

    def _fill_from_rotations(
        self,
        image: np.ndarray | None,
        result: dict[str, Any],
        started: float | None = None,
    ) -> dict[str, Any]:
        if image is None or not any(result.get(f) is None for f in self._ROTATION_FIELDS):
            return result

        # The first pass is the best estimate of what a retry costs on this host.
        longest_pass = time.monotonic() - started if started is not None else 0.0

        for build in self._RETRY_PASSES:
            missing = [f for f in self._ROTATION_FIELDS if result.get(f) is None]
            if not missing:
                break
            if started is not None and (
                time.monotonic() - started + longest_pass > OCR_TIME_BUDGET_SECONDS
            ):
                # Another pass would not finish in time. Return what was read;
                # the missing fields stay empty for the user to type in.
                logger.info("ocr.retry_budget_exhausted", extra={"missing": missing})
                break
            pass_started = time.monotonic()
            try:
                variant = build(image)
                if variant is None:
                    continue
                second = self.process_image(variant, _allow_rotation=False)
            except Exception:
                logger.exception("ocr.retry_pass_failed")
                continue
            finally:
                longest_pass = max(longest_pass, time.monotonic() - pass_started)
            for field in missing:
                value = second.get(field)
                if value:
                    result[field] = value
                    result["confidence"][field] = second.get("confidence", {}).get(field, 0.0)
        return result

    _EXCLUDE_KEYWORDS = re.compile(
        r"(?:SCHEDULE|WARNING|PRESCRIPTION|CAUTION|INCLUSIVE|TAXES|RETAIL|EXPIRY|DIETARY|SUPPLEMENT|NUTRITIONAL|INGREDIENTS?|DOSAGE|STORAGE|COMPOSITION)\b"
        r"|\b(?:STORE|KEEP|PRICE|RS|MRP|B\.?NO|BATCH|LOT|MFG|MFD|MFR|EXP|LIC|NET|WT|QTY)\b",
        re.IGNORECASE,
    )

    _PROSE_WORD = re.compile(r"\b(?:WITH|FOR|AND|THE|OF|IN|TO|BY|AS|PER|NOT|USE)\b", re.IGNORECASE)
    _EXCLUDE_SUBSTRINGS: ClassVar[list[str]] = [
        "SCHEDULE",
        "WARNING",
        "PRESCRIPTION",
        "STORE",
        "CAUTION",
        "INCLUSIVE",
        "TAXES",
        "PRICE",
        "RETAIL",
        "MRP",
        "BATCH",
        "LOT",
        "MFG",
        "MFD",
        "MFR",
        "EXPIRY",
        "LIC",
    ]
    _DOSAGE_FORM_TERMS: ClassVar[set[str]] = {
        "TABLET",
        "TABLETS",
        "TAB",
        "TABS",
        "CAPSULE",
        "CAPSULES",
        "CAP",
        "CAPS",
        "SYRUP",
        "SUSPENSION",
        "INJECTION",
        "INJECTABLE",
        "DROPS",
        "DROP",
        "GEL",
        "CREAM",
        "OINTMENT",
        "LOTION",
        "POWDER",
        "SACHET",
        "SACHETS",
        "SPRAY",
        "SOLUTION",
        "DISPERSIBLE",
        "ORALLY",
        "DISINTEGRATING",
        "CHEWABLE",
        "EFFERVESCENT",
        "LOZENGE",
        "LOZENGES",
        "PATCH",
        "INHALER",
        "SUPPOSITORY",
        "ORAL",
        "DISSOLVING",
        "SUBLINGUAL",
        "EXTENDED",
        "RELEASE",
        "MODIFIED",
        "IMMEDIATE",
        "DELAYED",
        "ENTERIC",
        "COATED",
        "CONTAINS",
        "EACH",
    }
    _LABEL_VALUE_RE = re.compile(r"^[A-Z]{2,8}[\.\:\-]\s*[\d₹]")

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
        if not text:
            return 0.0
        best = 0.0
        if getattr(self, "brand_dict", None):
            match = process.extractOne(
                text, self.brand_dict, scorer=fuzz.token_set_ratio, score_cutoff=70
            )
            if match:
                best = max(best, match[1] / 100.0)
        if getattr(self, "drug_dict", None):
            match = process.extractOne(
                text, self.drug_dict, scorer=fuzz.token_set_ratio, score_cutoff=70
            )
            if match:
                best = max(best, 0.7 * (match[1] / 100.0))
        return best

    def _name_candidate_score(self, c: dict[str, Any], image_height: int) -> float:
        text = c["cleaned_text"]
        words = re.findall(r"[A-Z]+", text.upper())
        if len(text) < 3 or re.fullmatch(r"[\d\s./%-]+(?:MG|MCG|G|ML|IU)?", text.upper()):
            return 0.0
        if self._STRENGTH_ONLY.fullmatch(text.upper()):
            return 0.0
        if self._PROSE_WORD.search(text):
            return 0.0
        if c.get("is_composition_text"):
            return 0.0
        letters_only = re.sub(r"[^A-Za-z]", "", text)
        if letters_only and letters_only.islower():
            return 0.0
        if words and all(word in self._COMMON_NAME_WORDS for word in words):
            return 0.0
        if self._is_dosage_form_phrase(text) or self._looks_like_label_value(text):
            return 0.0
        if any(self._is_corp_word(word) for word in words):
            return 0.0
        if c.get("non_product_line"):
            return 0.0
        if c.get("near_corporate_context"):
            return 0.0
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
        s *= 1.0 + 2.5 * dict_score
        s *= c.get("prominence", 1.0)
        s *= 1.0 + min(c.get("raw_frequency", 1), 3) * 0.35
        s *= 1.0 + c.get("ner_score", 0.0) * 8.0
        if text.isupper() and text.isalpha():
            s *= 1.2

        if c.get("is_composition_text"):
            s *= 0.5

        return s

    def _extract_drug_name(
        self,
        raw_lines: list[str],
        blocks: list[dict[str, Any]],
        image_height: int,
        composition_names: list[str] | None = None,
    ) -> str | None:
        merged = self._group_into_lines(blocks)
        ner_candidates = self._ner_name_candidates(raw_lines)
        candidates = []
        seen = set()
        for m in merged:
            raw_t = m["text"]
            if self._is_excluded(raw_t):
                continue
            cleaned_t = re.sub(r"^[^\w\s]+|[^\w\s]+$", "", raw_t).strip()
            if len(cleaned_t) > 2 and not cleaned_t.isdigit() and cleaned_t.upper() not in seen:
                seen.add(cleaned_t.upper())
                avg_conf = (
                    sum(b["conf"] for b in m["blocks"]) / len(m["blocks"]) if m["blocks"] else 1.0
                )
                prominence = max((b.get("prominence", 1.0) for b in m["blocks"]), default=1.0)
                is_composition_text = bool(composition_names) and any(
                    fuzz.ratio(cleaned_t.upper(), name.upper()) >= 90
                    or fuzz.token_set_ratio(cleaned_t.upper(), name.upper()) >= 95
                    for name in composition_names
                )
                candidates.append(
                    {
                        "cleaned_text": cleaned_t,
                        "height": m["max_height"],
                        "width": m.get("span_width", 0),
                        "y_top": min(b["y_top"] for b in m["blocks"]),
                        "word_count": len(cleaned_t.split()),
                        "conf": avg_conf,
                        "dict_score": self._drug_dict_score(cleaned_t),
                        "prominence": prominence,
                        "raw_frequency": sum(
                            1 for raw_line in raw_lines if cleaned_t.upper() == raw_line.upper()
                        ),
                        "ner_score": max(
                            (
                                score
                                for entity, score in ner_candidates
                                if fuzz.ratio(cleaned_t, entity) >= 90
                            ),
                            default=0.0,
                        ),
                        "exact_ner": any(
                            fuzz.ratio(cleaned_t, entity) >= 90 for entity, _ in ner_candidates
                        ),
                        "is_composition_text": is_composition_text,
                        "vertical": bool(m.get("vertical")),
                        "non_product_line": self._is_non_product_line(cleaned_t, ner_candidates),
                        "near_corporate_context": self._has_corporate_context(cleaned_t, raw_lines),
                    }
                )

        existing = {candidate["cleaned_text"].upper() for candidate in candidates}
        for raw_line in raw_lines:
            cleaned_t = re.sub(r"^[^\w\s]+|[^\w\s]+$", "", raw_line).strip()
            if (
                cleaned_t.upper() in existing
                or len(cleaned_t) < 3
                or self._is_excluded(cleaned_t)
                or self._name_is_invalid(cleaned_t)
                or self._is_non_product_line(cleaned_t, ner_candidates)
            ):
                continue
            ner_score = max(
                (score for entity, score in ner_candidates if fuzz.ratio(cleaned_t, entity) >= 90),
                default=0.0,
            )
            if not ner_score:
                continue
            candidates.append(
                {
                    "cleaned_text": cleaned_t,
                    "height": 1.0,
                    "width": len(cleaned_t),
                    "y_top": image_height,
                    "word_count": len(cleaned_t.split()),
                    "conf": 1.0,
                    "dict_score": self._drug_dict_score(cleaned_t),
                    "prominence": 1.0,
                    "raw_frequency": sum(
                        1 for raw_value in raw_lines if cleaned_t.upper() == raw_value.upper()
                    ),
                    "ner_score": ner_score,
                    "exact_ner": True,
                    "is_composition_text": False,
                    "non_product_line": False,
                    "near_corporate_context": self._has_corporate_context(cleaned_t, raw_lines),
                }
            )

        existing = {candidate["cleaned_text"].upper() for candidate in candidates}
        for raw_line in raw_lines:
            cleaned_t = re.sub(r"^[^\w\s]+|[^\w\s]+$", "", raw_line).strip()
            if (
                cleaned_t.upper() in existing
                or not re.fullmatch(r"[A-Z][A-Z0-9&./-]{2,24}", cleaned_t)
                or self._name_is_invalid(cleaned_t)
                or self._is_non_product_line(cleaned_t, ner_candidates)
            ):
                continue
            candidates.append(
                {
                    "cleaned_text": cleaned_t,
                    "height": 1.0,
                    "width": len(cleaned_t),
                    "y_top": image_height,
                    "word_count": 1,
                    "conf": 1.0,
                    "dict_score": self._drug_dict_score(cleaned_t),
                    "prominence": 1.0,
                    "raw_frequency": sum(
                        1 for raw_value in raw_lines if cleaned_t.upper() == raw_value.upper()
                    ),
                    "ner_score": 0.8,
                    "exact_ner": False,
                    "is_composition_text": False,
                    "non_product_line": False,
                    "near_corporate_context": self._has_corporate_context(cleaned_t, raw_lines),
                }
            )

        if not candidates:
            return None

        candidates = [
            candidate
            for candidate in candidates
            if self._name_candidate_score(candidate, image_height) > 0
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda c: self._name_candidate_score(c, image_height), reverse=True)
        non_composition = [
            candidate for candidate in candidates if not candidate["is_composition_text"]
        ]
        if non_composition:
            candidates = non_composition
        uppercase_brands = [
            candidate
            for candidate in candidates
            if candidate["cleaned_text"].isalpha()
            and candidate["cleaned_text"].isupper()
            and not candidate.get("near_corporate_context")
            and (
                candidate.get("exact_ner")
                or candidate.get("raw_frequency", 0) > 1
                or candidate.get("dict_score", 0.0) >= 0.5
            )
        ]
        if uppercase_brands:
            candidates = uppercase_brands
        top = candidates[0]
        refined = self._refine_name(top["cleaned_text"], raw_lines, conf=top["conf"])
        if refined and not self._name_is_invalid(refined):
            return refined
        return None

    def _ner_name_candidates(self, raw_lines: list[str]) -> list[tuple[str, float]]:
        self._ner_entities = []
        if self.nlp_gen is None or not raw_lines:
            return []
        try:
            doc = self.nlp_gen("\n".join(raw_lines))
        except Exception:
            return []
        candidates = []
        for entity in doc.ents:
            text = entity.text.strip()
            self._ner_entities.append((text, entity.label_))
            if entity.label_ not in {"PRODUCT", "ORG"} or len(text) < 3:
                continue
            if any(fuzz.token_set_ratio(text, line) >= 92 for line in raw_lines):
                candidates.append((text, 1.0 if entity.label_ == "PRODUCT" else 0.8))
        return candidates

    def _is_non_product_line(
        self,
        value: str,
        # Callers pass the NER shortlist so this check can use it; the current
        # rules are purely lexical and do not consult it yet.
        ner_candidates: list[tuple[str, float]],  # noqa: ARG002
    ) -> bool:
        if re.search(
            r"\b(?:PLOT|ROAD|ROUTE|NAGAR|ESTATE|INDUSTRIAL|FLOOR|UNIT|PIN|DIST|EMAIL|TEL|PHONE)\b",
            value,
            re.I,
        ):
            return True
        if re.search(r"\b\d{6}\b|\b\d{2,5}[/-]\d{2,5}\b", value):
            return True
        return any(
            label in {"LOC", "GPE", "CARDINAL", "ORDINAL", "PERSON"}
            and fuzz.token_set_ratio(value, entity) >= 90
            for entity, label in getattr(self, "_ner_entities", [])
        )

    @staticmethod
    def _has_corporate_context(value: str, raw_lines: list[str]) -> bool:
        for index, line in enumerate(raw_lines):
            if line.strip().upper() != value.strip().upper():
                continue
            nearby = " ".join(raw_lines[max(0, index - 2) : index + 3])
            return bool(
                re.search(
                    r"\b(?:LABORATOR(?:Y|IES)|PHARMA|MANUFACTURED|MARKETED|PRIVATE|LIMITED)\b",
                    nearby,
                    re.I,
                )
                or any(
                    MedicineOCREngine._is_corp_word(word)
                    for word in re.findall(r"[A-Za-z]+", nearby)
                    if len(word) >= 6
                )
            )
        return False

    @classmethod
    def _name_is_invalid(cls, value: str) -> bool:
        words = re.findall(r"[A-Z]+", value.upper())
        letters = re.sub(r"[^A-Z]", "", value.upper())
        return (
            len(value.strip()) < 4
            or (bool(letters) and not re.search(r"[AEIOU]", letters))
            or bool(re.match(r"^(?:TO|BY|FROM|FOR|THE)\b", value.strip(), re.I))
            or cls._is_dosage_form_phrase(value)
            or bool(cls._LABEL_VALUE_RE.match(value.strip().upper()))
            or (bool(words) and all(word in cls._COMMON_NAME_WORDS for word in words))
            or (bool(words) and any(cls._is_corp_word(word) for word in words))
            or bool(
                re.fullmatch(
                    r"[\d\s./%-]*(?:MG|MCG|G|ML|IU)(?:[\d\s./%-]*(?:MG|MCG|G|ML|IU))*",
                    value.upper(),
                )
            )
        )

    _STRENGTH_ONLY = re.compile(r"[\d\s./%-]*(?:MG|MCG|G|ML|IU)(?:[\d\s./%-]*(?:MG|MCG|G|ML|IU))*")
    _STRENGTH_RE = re.compile(r"\d+(?:\.\d+)?\s?(?:MG|MCG|G|ML|%|IU)\b", re.IGNORECASE)

    def _extract_composition(
        self, raw_lines: list[str], blocks: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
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
                evidence = self._chemical_ocr_evidence(name, raw_lines)
                if not evidence or key in seen:
                    continue
                seen.add(key)
                strength_match = self._STRENGTH_RE.search(evidence)
                strength = (
                    strength_match.group(0).upper().replace(" ", "") if strength_match else None
                )
                if not strength:
                    continue
                composition.append(
                    {
                        "name": name,
                        "strength": strength,
                        "confidence": self._get_field_conf(name, blocks),
                        "source": "scispacy",
                    }
                )

            composition = [
                item
                for item in composition
                if not any(
                    item is other
                    or re.sub(r"\W+", "", item["name"]).upper()
                    == re.sub(r"\W+", "", other["name"]).upper()
                    or re.sub(r"\W+", "", item["name"]).upper()
                    not in re.sub(r"\W+", "", other["name"]).upper()
                    for other in composition
                    if len(other["name"]) > len(item["name"])
                )
            ]

        if not composition and getattr(self, "drug_dict", None):
            for line in raw_lines:
                cleaned = re.sub(r"^[^\w\s]+|[^\w\s]+$", "", line).strip()
                if len(cleaned) < 4 or self._is_excluded(cleaned) or self._looks_mashed(cleaned):
                    continue
                match = self._best_dict_match(
                    cleaned, self.drug_dict, fuzz.token_set_ratio, score_cutoff=85
                )
                if not match:
                    continue
                key = match[0].upper()
                if key in seen:
                    continue
                seen.add(key)
                strength_match = self._STRENGTH_RE.search(line)
                strength = (
                    strength_match.group(0).upper().replace(" ", "") if strength_match else None
                )
                composition.append(
                    {
                        "name": match[0],
                        "strength": strength,
                        "confidence": self._get_field_conf(cleaned, blocks),
                        "source": "drug_dict_fallback",
                    }
                )

        return composition

    def _chemical_ocr_evidence(self, entity: str, raw_lines: list[str]) -> str | None:
        entity_clean = re.sub(r"\W+", "", entity).upper()
        if len(entity_clean) < 4 or self._is_excluded(entity):
            return None
        matches = []
        for index, line in enumerate(raw_lines):
            line_clean = re.sub(r"\W+", "", line).upper()
            if entity_clean not in line_clean:
                continue
            context = raw_lines[index : min(len(raw_lines), index + 2)]
            context_text = " ".join(context)
            if re.search(r"EXCIPIENT|COLOUR|COLOR|FLAVOUR|FLAVOR|Q\.S\b", context_text, re.I):
                return None
            if self._is_dosage_form_phrase(line) or self._looks_mashed(line):
                continue
            strength_on_line = bool(self._STRENGTH_RE.search(line))
            strength_on_next = index + 1 < len(raw_lines) and bool(
                self._STRENGTH_RE.search(raw_lines[index + 1])
            )
            matches.append((strength_on_line, strength_on_next, -len(line_clean), context_text))
        if not matches:
            return None
        matches.sort(reverse=True)
        return matches[0][3]

    @staticmethod
    def _format_composition(composition: list[dict[str, Any]]) -> str | None:
        if not composition:
            return None
        parts = []
        for c in composition:
            parts.append(f"{c['name']} {c['strength']}" if c["strength"] else c["name"])
        return " + ".join(parts)

    _CORP_KEYWORDS = re.compile(
        r"(?:PHARMACEUTICALS?|LABORATORIES|INDUSTRIES|LIMITED|PHARMA|LABS|CORP)\b"
        r"|\b(?:PVT|LTD|INC|CO)\b",
        re.IGNORECASE,
    )
    _MFG_EXCLUDE = re.compile(
        r"\b(?:LIC|LIC\.NO|MFG\.LIC|EMAIL|CUSTOMERCARE|CUSTOMER|PLOT|ESTATE|REGISTERED|TRADE|REGD|HOUSE)\b",
        re.IGNORECASE,
    )

    _CERTIFICATION_PHRASE = re.compile(
        r"(?:WHO[\s\-]*GMP|GMP|CGMP|CERTIF|ACCREDIT|\bISO\s*\d*)",
        re.IGNORECASE,
    )

    _MFG_ROLE_RE = re.compile(r"\b(?:MANUFACTURED|MFG|MFD)\b", re.IGNORECASE)
    _MKT_ROLE_RE = re.compile(r"\b(?:MARKETED|MKT)\b", re.IGNORECASE)

    KNOWN_MANUFACTURER_MIN = 95

    def _matches_known_manufacturer(self, text: str) -> bool:
        if not text or not getattr(self, "mfg_dict", None):
            return False
        match = process.extractOne(
            text,
            self.mfg_dict,
            scorer=fuzz.token_set_ratio,
            score_cutoff=self.KNOWN_MANUFACTURER_MIN,
        )
        return match is not None

    def _mfg_candidate_score(self, raw_text: str, conf: float) -> float:
        if self._MFG_ROLE_RE.search(raw_text):
            role_weight = 1.0
        elif self._MKT_ROLE_RE.search(raw_text):
            role_weight = 0.4
        else:
            role_weight = 0.7

        score = conf * role_weight
        if self._matches_known_manufacturer(raw_text):
            score *= 3.0
        digit_ratio = sum(ch.isdigit() for ch in raw_text) / len(raw_text) if raw_text else 0.0
        if digit_ratio > 0.25:
            score *= 0.5
        if raw_text.count(",") >= 3:
            score *= 0.7
        return score

    def _extract_mfg_name(
        self,
        lines: list[dict[str, Any]],
        blocks: list[dict[str, Any]],
        raw_lines: list[str],
    ) -> str | None:
        candidates = []

        for line in lines:
            t = line["text"]
            if self._MFG_EXCLUDE.search(t) or not self._CORP_KEYWORDS.search(t):
                continue
            cleaned = self._clean_mfg_candidate(t)
            if cleaned and self._is_company_name(cleaned):
                conf = (
                    sum(b["conf"] for b in line["blocks"]) / len(line["blocks"])
                    if line.get("blocks")
                    else 1.0
                )
                candidates.append((cleaned, conf, t))

        for b in blocks:
            t = b["text"]
            if self._MFG_EXCLUDE.search(t) or not self._CORP_KEYWORDS.search(t):
                continue
            cleaned = self._clean_mfg_candidate(t)
            if cleaned and self._is_company_name(cleaned):
                candidates.append((cleaned, b.get("conf", 1.0), t))

        if not candidates:
            return None

        best_cleaned, best_conf, _ = max(
            candidates, key=lambda c: self._mfg_candidate_score(c[2], c[1])
        )
        reconciled = self._reconcile_with_raw_lines(best_cleaned, raw_lines, conf=best_conf)

        if self._is_company_name(reconciled):
            return reconciled
        return best_cleaned if self._is_company_name(best_cleaned) else None

    @classmethod
    def _is_company_name(cls, cleaned: str) -> bool:
        if not cleaned or len(cleaned) < 4:
            return False
        if cls._CERTIFICATION_PHRASE.search(cleaned):
            return False
        return bool(cls._CORP_KEYWORDS.search(cleaned))

    @classmethod
    def _clean_mfg_candidate(cls, candidate: str) -> str:
        candidate = re.sub(
            r"^(?:MANUFACTURED|MFG|MARKETED|MFD|MKT)\s*(?:IN\s+INDIA\s+)?(?:BY)?\s*:?\s*",
            "",
            candidate,
            flags=re.I,
        )
        candidate = re.sub(
            r"\b\d+\s*(?:TABLETS?|TABS?|CAPSULES?|CAPS?)\b", "", candidate, flags=re.I
        )
        words = candidate.split()
        valid_words = [w for w in words if len(w) > 1 or w.isupper()]
        return " ".join(valid_words).strip(" :.-,()")

    _BATCH_KEY = re.compile(
        r"\b(?:B\.?\s*NO\.?|(?:BATCH|LOT)(?:\s*(?:NO|NUMBER)\.?)?|B\.N\.)\b",
        re.IGNORECASE,
    )

    _BARE_NO_KEY = re.compile(r"\bNOS?\.?\s*[:\-]?", re.IGNORECASE)
    _NO_QUALIFIER_EXCLUDE = re.compile(
        r"(?:LIC|LICENCE|LICENSE|PLOT|SR|SERIAL|REG|REGD|GST|FSSAI|TEL|PHONE|MOB|"
        r"CARE|CIN|PAN|D\.?L|M\.?L|H\.?S\.?N|UNIT|FLAT|GALA|SHOP|DOOR|ROOM|"
        r"HOUSE|SURVEY|KHASRA|WARD|BLOCK)\W{0,3}$",
        re.IGNORECASE,
    )
    _BARE_NO_MIN_LEN = 4
    _NEXT_LINE_MIN_LEN = 5
    _BATCH_VAL_ADJACENT = re.compile(r"^[\s:\-#]*([A-Z0-9\-/]{3,15})", re.IGNORECASE)

    _ORPHAN_BATCH = re.compile(r"^[#:\s]*([A-Z0-9][A-Z0-9\-/]{4,14})[.,]?$", re.IGNORECASE)
    _MARKED_BATCH = re.compile(r"#\s*([A-Z0-9][A-Z0-9\-/]{3,14})\b", re.IGNORECASE)
    _ORPHAN_EXCLUDE = re.compile(
        r"\b(?:MFG|MFD|EXP|LIC|MRP|RS|TABS?|TABLETS?|CAPS?|ML|MG|GM|BATCH|LOT|NO)\b",
        re.IGNORECASE,
    )

    # A town joined to an Indian PIN code, which is a postal address rather than
    # a batch. On med4 the batch panel is not in frame at all — ground truth is
    # correctly null — and the reader returned "RIDWAR-249403", assembled from
    # the OCR fragments 'idwar' (Haridwar) and '249403.U' (the PIN, plus the
    # start of Uttarakhand).
    #
    # That is the worst failure this reader has: not a blank, and not a garbled
    # string a user would obviously correct, but a plausible batch number
    # invented from an address on a photo containing no batch at all. It then
    # gets looked up, and can resolve to a real recall for a different medicine.
    #
    # Both conditions are needed, and the thresholds are measured against all
    # 6,365 batch numbers in the registry rather than chosen by eye:
    #   >= 5 letters   — 3-letter prefixes are extremely common (194 real
    #                    batches match at >=3, e.g. ABC240032)
    #   a separator    — without it, BILLF210125 and BREMD210001 are caught
    # Together: zero false rejections across the whole registry.
    _ADDRESS_PIN_SHAPE = re.compile(r"^[A-Z]{5,}[\s\-/,.]+[1-8]\d{5}$", re.IGNORECASE)

    _SHELF_LIFE = re.compile(
        r"(?:BEST\s*BEFORE|EXPIRES?|EXPIRY|USE\s*BEFORE|BB)\D{0,12}?(\d{1,3})\s*MONTHS?"
        r"|(\d{1,3})\s*MONTHS?\s*FROM\s*(?:THE\s*)?(?:DATE\s*OF\s*)?"
        r"(?:MFG|MFD|MANUFACTUR\w*|PACKAGING|PKG)",
        re.IGNORECASE,
    )
    _MAX_SHELF_LIFE_MONTHS = 120

    _MFG_KEY = re.compile(
        r"\b(?:MFG|MFD|MFR|[A-Z]F[GD])\.?\s*(?:DATE|DT)?\.?\s*[:\-]?", re.IGNORECASE
    )
    _EXP_KEY = re.compile(r"(?:EXP(?:\s*IRY)?|EXPIRY)\.?\s*(?:DATE|DT)?\.?\s*[:\-]?", re.IGNORECASE)

    _STAMPED_DATE = re.compile(r"[$¥￥€£₹#*@§](\s*\d{1,2}\s*[/.\-]\s*\d{2,4})")
    _LIC_KEY = re.compile(r"\b(?:LIC|LIC\.NO|MFG\.LIC)\b", re.IGNORECASE)

    _DATE_VAL_PATTERN = re.compile(
        r"([A-Z]{3}[\.\-/\s]?\d{2,4}|\d{1,2}[\.\-/\s]\d{1,2}[\.\-/\s]\d{2,4}|\d{1,2}[\.\-/\s]\d{2,4})",
        re.IGNORECASE,
    )
    _BATCH_VAL_PATTERN = re.compile(r"([A-Z0-9\-/]{3,15})", re.IGNORECASE)

    _NOISE_CUTOFF = re.compile(
        r"(?:M\.?\s*R\.?\s*P\b|MAX\b|RETAIL\b|PRICE\b|RS\b\.?|MFG\b"
        r"|EXP\b|INCL\b|TAXES\b|PER\b|TABS?\b).*",
        re.IGNORECASE,
    )

    _OCR_ZERO_FOR_O = re.compile(r"(?<=[A-Z])0(?=[A-Z])")
    _OCR_O_FOR_ZERO = re.compile(r"(?<=[0-9])O(?=[0-9])")

    def _clean_batch_val(self, batch_raw: str) -> str:
        batch_raw = self._OCR_ZERO_FOR_O.sub("O", batch_raw.upper())
        batch_raw = self._OCR_O_FOR_ZERO.sub("0", batch_raw)
        batch_clean = batch_raw.strip(" :.-_")
        batch_clean = re.sub(r"(?:M|MR|MRP|RS|M\.R\.P)$", "", batch_clean, flags=re.IGNORECASE)
        return batch_clean.strip(" :.-_")

    def _extract_batch_and_dates(self, lines: list[dict[str, Any]]):
        batch_number = None
        mfg_date = None
        exp_date = None

        for i, line in enumerate(lines):
            t = re.sub(r"\b0([A-Za-z]{2})\b", r"O\1", line["text"])

            if not batch_number:
                match_k = self._BATCH_KEY.search(t)
                if match_k:
                    after_key = self._NOISE_CUTOFF.sub("", t[match_k.end() :])
                    match_v = self._BATCH_VAL_ADJACENT.match(after_key)
                    if match_v:
                        batch_number = self._clean_batch_val(match_v.group(1))
                    elif i + 1 < len(lines):
                        batch_number = self._batch_from_next_line(lines[i + 1]["text"])

            if not mfg_date and not self._LIC_KEY.search(t):
                match_k = self._MFG_KEY.search(t)
                if match_k:
                    after_key = t[match_k.end() :]
                    match_v = self._DATE_VAL_PATTERN.search(after_key)
                    if match_v:
                        parsed_date = self._clean_date_string(match_v.group(1))
                        if parsed_date:
                            mfg_date = parsed_date
                    elif (
                        i + 1 < len(lines)
                        and not self._LIC_KEY.search(lines[i + 1]["text"])
                        and not self._is_date_legend(t)
                    ):
                        match_v = self._DATE_VAL_PATTERN.search(lines[i + 1]["text"])
                        if match_v:
                            parsed_date = self._clean_date_string(match_v.group(1))
                            if parsed_date:
                                mfg_date = parsed_date

            if not exp_date:
                match_k = self._EXP_KEY.search(t)
                if match_k:
                    after_key = t[match_k.end() :]
                    match_v = self._DATE_VAL_PATTERN.search(after_key)
                    if match_v:
                        parsed_date = self._clean_date_string(match_v.group(1))
                        if parsed_date:
                            exp_date = parsed_date
                    elif i + 1 < len(lines) and not self._is_date_legend(t):
                        match_v = self._DATE_VAL_PATTERN.search(lines[i + 1]["text"])
                        if match_v:
                            parsed_date = self._clean_date_string(match_v.group(1))
                            if parsed_date:
                                exp_date = parsed_date

        if not mfg_date or not exp_date:
            mfg_date, exp_date = self._stamped_dates(lines, mfg_date, exp_date)

        if not batch_number:
            batch_number = self._batch_from_bare_no(lines)
        if not batch_number and self._has_batch_key(lines):
            batch_number = self._orphan_batch(lines, mfg_date, exp_date)
        if batch_number:
            batch_number = self._merge_split_batch(batch_number, lines)

        # Last gate, after every path and after the split-merge, because the
        # address shape is often only complete once the fragments are joined:
        # med4 produced 'idwar' and '249403.U' as separate boxes and became
        # "RIDWAR-249403" here. Guarding the individual candidate paths missed
        # it for exactly that reason.
        if batch_number and self._ADDRESS_PIN_SHAPE.match(batch_number):
            logger.debug("batch.rejected_address_shape %s", batch_number)
            batch_number = None

        return batch_number, mfg_date, exp_date

    def _merge_split_batch(self, batch_number: str, lines: list[dict[str, Any]]) -> str:
        prefix = batch_number.upper()
        pattern = re.compile(re.escape(prefix) + r"[A-Z0-9\-/]+")

        candidates: set[str] = set()
        for line in lines:
            for match in pattern.finditer(line["text"].upper()):
                cleaned = self._clean_batch_val(self._NOISE_CUTOFF.sub("", match.group(0)))
                if cleaned.startswith(prefix) and len(cleaned) > len(prefix):
                    candidates.add(cleaned)

        return candidates.pop() if len(candidates) == 1 else batch_number

    def _batch_from_next_line(self, text: str) -> str | None:
        if self._ORPHAN_EXCLUDE.search(text):
            return None
        match = self._BATCH_VAL_ADJACENT.match(self._NOISE_CUTOFF.sub("", text.strip()))
        if not match:
            return None
        candidate = self._clean_batch_val(match.group(1))
        if len(candidate) < self._NEXT_LINE_MIN_LEN or not any(c.isdigit() for c in candidate):
            return None
        return candidate

    def _is_date_legend(self, text: str) -> bool:
        return bool(
            re.search(r"SEE\s*CODING|ON\s*PACK", text, re.IGNORECASE)
            or (self._MFG_KEY.search(text) and self._EXP_KEY.search(text))
        )

    def _stamped_dates(
        self, lines: list[dict[str, Any]], mfg_date: str | None, exp_date: str | None
    ) -> tuple[str | None, str | None]:
        if mfg_date and exp_date:
            return mfg_date, exp_date

        found: list[str] = []
        for line in lines:
            for match in self._STAMPED_DATE.finditer(line["text"]):
                parsed = self._clean_date_string(match.group(1))
                if parsed and parsed not in found:
                    found.append(parsed)

        if len(found) != 2:
            return mfg_date, exp_date

        earlier, later = sorted(found, key=lambda d: (d.split("/")[1], d.split("/")[0]))
        return (mfg_date or earlier), (exp_date or later)

    def _has_batch_key(self, lines: list[dict[str, Any]]) -> bool:
        return any(self._BATCH_KEY.search(line["text"]) for line in lines)

    def _orphan_batch(
        self, lines: list[dict[str, Any]], mfg_date: str | None, exp_date: str | None
    ) -> str | None:
        seen: set[str] = set()
        marked: set[str] = set()
        for line in lines:
            text = line["text"].strip()
            if self._ORPHAN_EXCLUDE.search(text):
                continue

            for stamp in self._MARKED_BATCH.finditer(text):
                stamped = self._clean_batch_val(stamp.group(1))
                if any(c.isdigit() for c in stamped) and any(c.isalpha() for c in stamped):
                    marked.add(stamped.upper())

            match = self._ORPHAN_BATCH.match(text)
            if not match:
                continue
            candidate = self._clean_batch_val(match.group(1))
            if self._MARKED_BATCH.search(text):
                marked.add(candidate.upper())
            if not (any(c.isdigit() for c in candidate) and any(c.isalpha() for c in candidate)):
                continue
            if candidate.upper() in {
                (mfg_date or "").upper(),
                (exp_date or "").upper(),
            }:
                continue
            seen.add(candidate.upper())

        if len(marked) == 1:
            return marked.pop()
        return seen.pop() if len(seen) == 1 else None

    def _derive_expiry(self, lines: list[dict[str, Any]], mfg_date: str | None) -> tuple:
        if not mfg_date or not isinstance(mfg_date, str):
            return None, None

        parsed = re.match(r"^(\d{1,2})/(\d{4})$", mfg_date.strip())
        if not parsed:
            return None, None

        for line in lines:
            match = self._SHELF_LIFE.search(line["text"])
            if not match:
                continue
            months = int(match.group(1) or match.group(2))
            if not 1 <= months <= self._MAX_SHELF_LIFE_MONTHS:
                continue

            month, year = int(parsed.group(1)), int(parsed.group(2))
            total = (month - 1) + months
            derived = f"{total % 12 + 1:02d}/{year + total // 12}"
            return derived, f"{months} months from manufacture"

        return None, None

    def _batch_from_bare_no(self, lines: list[dict[str, Any]]) -> str | None:
        for line in lines:
            text = re.sub(r"\b0([A-Za-z]{2})\b", r"O\1", line["text"])
            match_k = self._BARE_NO_KEY.search(text)
            if not match_k:
                continue
            if self._NO_QUALIFIER_EXCLUDE.search(text[: match_k.start()]):
                continue

            after_key = self._NOISE_CUTOFF.sub("", text[match_k.end() :])
            match_v = self._BATCH_VAL_ADJACENT.match(after_key)
            if not match_v:
                continue

            candidate = self._clean_batch_val(match_v.group(1))
            if len(candidate) >= self._BARE_NO_MIN_LEN and any(c.isdigit() for c in candidate):
                return candidate
        return None


_engine = MedicineOCREngine()


def extract_medicine_info(
    input_source: str | bytes | np.ndarray, debug: bool = False
) -> dict[str, Any]:
    return _engine.process_image(input_source, debug=debug)
