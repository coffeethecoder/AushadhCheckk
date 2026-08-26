import logging
import re
import statistics

import cv2
import numpy as np

try:
    import spacy
except ImportError:
    spacy = None
from pathlib import Path
from typing import Any, ClassVar

import dateparser
from rapidfuzz import fuzz, process
from rapidocr_onnxruntime import RapidOCR

from app.anomaly.logo_geometry import measure_logo
from app.anomaly.text_validation import measure_alignment
from app.preprocessing.threshold import emphasise_low_contrast_text

logger = logging.getLogger("aushadhcheck.ml.ocr")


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
            cls._instance.ocr = RapidOCR()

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
                    cls._instance.drug_dict = [
                        line.strip() for line in f if line.strip()
                    ]

            cls._instance.mfg_dict = []
            mfg_dict_path = data_dir / "manufacturer_dictionary.txt"
            if mfg_dict_path.exists():
                with mfg_dict_path.open(encoding="utf-8") as f:
                    cls._instance.mfg_dict = [
                        line.strip() for line in f if line.strip()
                    ]

            cls._instance.brand_dict = []
            cls._instance.brand_dict_path = data_dir / "brand_dictionary.txt"
            if cls._instance.brand_dict_path.exists():
                with cls._instance.brand_dict_path.open(encoding="utf-8") as f:
                    cls._instance.brand_dict = [
                        line.strip() for line in f if line.strip()
                    ]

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
    def _block_visual_features(cls, image: np.ndarray | None, box) -> tuple | None:
        crop = cls._crop_from_box(image, box)
        if crop is None or crop.size == 0:
            return None
        try:
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            _, binary = cv2.threshold(
                gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU
            )
            ink_ratio = float(np.count_nonzero(binary)) / binary.size
            hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
            saturation = float(np.mean(hsv[:, :, 1]))
            return ink_ratio, saturation
        except cv2.error:
            return None

    @staticmethod
    def _assign_prominence_scores(
        image: np.ndarray | None, blocks: list[dict[str, Any]]
    ) -> None:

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
        """Whether this piece of text runs down the label rather than across it.

        Judged on the bounding box's ASPECT RATIO, not on its corner angles.
        RapidOCR returns axis-aligned boxes — the top edge always has dy of
        exactly 0 — so the quad carries no orientation at all, and reading an
        angle off it says "horizontal" for every block on the label.

        What does survive is the shape. Seven characters printed sideways sit in
        a box 32 wide and 128 tall; the same characters printed across the label
        would be far wider than tall. The margin is deliberately generous, since
        a short string in an ordinary tall font ("IP", "60") is nearly square
        and must not be mistaken for a rotated one.
        """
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
        """Join OCR boxes that belong to the same printed line.

        Grouped along each block's OWN reading direction, which is the whole
        point. Batch and date panels on Indian blisters are commonly printed
        sideways up the edge of the foil, and the reader splits them into
        neighbouring boxes: med9 comes back as "MFD.MAR" and ".MAR.26" at 0.99
        confidence each, with "EXP.FEB" and "FEB.29" beside them.

        Grouping purely by y_center assumes text runs across the image. For a
        sideways panel the pieces of one line share an X coordinate and differ
        in Y, so that rule put every fragment on a line of its own, no line ever
        read "MFD.MAR.26", and the key was permanently separated from its value.
        Both dates were lost on a strip the reader had in fact read perfectly.

        Horizontal and vertical blocks are grouped separately — a sideways
        batch panel should never merge into a horizontal line of body text that
        happens to cross it.
        """
        if not blocks:
            return []
        if y_tolerance is None:
            # Derive from the text's own size rather than a fixed pixel count, so
            # grouping doesn't break on higher/lower resolution photos of a label.
            heights = [b["height"] for b in blocks if b.get("height")]
            median_h = statistics.median(heights) if heights else 12.0
            y_tolerance = max(6.0, min(median_h * 0.6, 20.0))

        grouped: list[dict[str, Any]] = []
        for vertical in (False, True):
            side = [b for b in blocks if bool(b.get("vertical")) is vertical]
            if not side:
                continue

            # The coordinate that stays PUT along a line, and the one that
            # advances along it. For upright text those are y and x; for a
            # sideways panel they swap.
            across = "x_center" if vertical else "y_center"

            start = "y_min" if vertical else "x_min"
            extent = "aabb_h" if vertical else "aabb_w"
            # Blister strips repeat the same panel several times down the foil.
            # Sharing an axis is therefore not enough to be the same line — med9
            # prints its batch/date block three times, and merging all three
            # produced "B.NO 6C NO.6C10138 B.NO 6C1", where the key landed
            # beside a fragment of the wrong repeat and the batch was lost.
            max_gap = max(y_tolerance * 4, 40.0)

            ordered = sorted(
                side, key=lambda b: (b.get(across, 0.0), b.get(start, 0.0))
            )
            lines: list[list[dict[str, Any]]] = []
            for b in ordered:
                if lines:
                    prev = lines[-1][-1]
                    same_axis = (
                        abs(prev.get(across, 0.0) - b.get(across, 0.0)) <= y_tolerance
                    )
                    gap = b.get(start, 0.0) - (
                        prev.get(start, 0.0) + prev.get(extent, 0.0)
                    )
                    if same_axis and gap <= max_gap:
                        lines[-1].append(b)
                        continue
                lines.append([b])

            for line in lines:
                line_sorted = sorted(line, key=lambda b: b.get(start, 0.0))
                text = " ".join(b["text"] for b in line_sorted)
                first, last = line_sorted[0], line_sorted[-1]
                if vertical:
                    span_width = (last["y_center"] - first["y_center"]) + last.get(
                        "width", 0
                    )
                else:
                    span_width = (last["x_left"] + last.get("width", 0)) - first[
                        "x_left"
                    ]
                grouped.append(
                    {
                        "text": text,
                        "blocks": line_sorted,
                        "y_center": sum(b["y_center"] for b in line_sorted)
                        / len(line_sorted),
                        "max_height": max(b["height"] for b in line_sorted),
                        "span_width": span_width,
                        "vertical": vertical,
                    }
                )

        # Restored to reading order so callers that look at the NEXT line still
        # see the label the way it is printed.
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
        """Like process.extractOne, but refuses to commit when the top match doesn't
        clearly beat the runner-up. A confident-looking score is meaningless if a
        different dictionary entry scores almost as well -- that's exactly the
        situation where a fuzzy snap silently substitutes the wrong name."""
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

    def _reconcile_with_raw_lines(
        self, candidate: str, raw_lines: list[str], conf: float
    ) -> str:
        """Recover the actual OCR line text behind a derived/cleaned candidate.
        Field-agnostic: safe to use for drug names, manufacturer names, or anything
        else built from a block/line rather than read verbatim."""
        if (
            conf >= 0.85
            and len(candidate.split()) <= 3
            and not re.search(r"\d", candidate)
        ):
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
            if (
                score > best_raw_score
                and score >= 75
                and not self._looks_mashed(cleaned)
            ):
                best_raw_score = score
                best_raw_match = cleaned

        if best_raw_match and (best_raw_score >= 78 or conf < 0.85):
            return best_raw_match
        return candidate

    def _refine_name(
        self, candidate: str | None, raw_lines: list[str], conf: float
    ) -> str | None:
        """Drug/generic-name specific refinement. Only this path snaps to
        drug_dict -- that dictionary holds drug names, so applying it to any other
        field (e.g. manufacturer) risks overwriting correct text with an unrelated
        drug name that happens to fuzzy-match."""
        if not candidate:
            return None

        candidate = self._reconcile_with_raw_lines(candidate, raw_lines, conf)

        # The dictionary RANKS candidates; it never replaces one. This used to
        # snap the read text to its closest registry entry at a similarity as
        # low as 60 across six thousand names, which is loose enough that almost
        # anything matches something: a genuine read of "TENDOHEAL" came back as
        # "ABLETS", and the Dettol bottle was renamed "PERMITOP ANTISCABIES
        # BATHING BAR" — a real product, just not the one in the photograph.
        #
        # Substituting a different medicine's name is the worst thing this
        # function could do. Invariant I4 has the user confirm what was READ,
        # and a name they never saw on the strip is not something they can
        # meaningfully check. Being in the registry makes a candidate more
        # likely to be the product (see _drug_dict_score, which feeds the
        # ranking); it says nothing about what is printed on this pack.
        return candidate

    def process_image(
        self,
        input_source: str | bytes | np.ndarray,
        debug: bool = False,  # noqa: ARG002 — part of the public signature; not yet read
        _allow_rotation: bool = True,
    ) -> dict[str, Any]:
        if isinstance(input_source, str):
            image = cv2.imread(input_source)
            if image is None:
                raise ValueError(f"Could not read image: {input_source}")
        elif isinstance(input_source, bytes):
            image = cv2.imdecode(
                np.frombuffer(input_source, np.uint8), cv2.IMREAD_COLOR
            )
        else:
            image = input_source

        image_height = image.shape[0] if image is not None else 0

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
                    # Which way this piece of text runs. Batch and date panels
                    # on Indian blisters are routinely printed sideways up the
                    # edge of the foil, and grouping assumes horizontal lines,
                    # so without this they never join up. See _group_into_lines.
                    "x_center": sum(xs) / len(xs),
                    "vertical": self._is_vertical_text(box, t),
                    # Axis-aligned extents. Needed to measure the GAP between
                    # neighbouring boxes, which is what separates one printed
                    # line from the next repeat of the same panel.
                    "aabb_w": max(xs) - min(xs),
                    "aabb_h": max(ys) - min(ys),
                    "x_min": min(xs),
                    "y_min": min(ys),
                    "conf": float(conf) if conf is not None else 1.0,
                }
            )

        self._assign_prominence_scores(image, blocks)

        reliable_blocks = [
            b for b in blocks if b["conf"] >= self.MIN_CONFIDENCE
        ] or blocks
        lines = self._group_into_lines(reliable_blocks)

        composition = self._extract_composition(raw_lines, reliable_blocks)
        generic_name = self._format_composition(composition)
        composition_names = [c["name"] for c in composition]
        drug_name = self._extract_drug_name(
            raw_lines, reliable_blocks, image_height, composition_names
        )
        mfg_name = self._extract_mfg_name(lines, reliable_blocks, raw_lines)
        batch_number, mfg_date, exp_date = self._extract_batch_and_dates(lines)
        # Only when the strip prints no expiry of its own. A printed date always
        # wins over arithmetic.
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

        # Packaging MEASUREMENTS, not conclusions. The backend applies the
        # thresholds and writes the wording — see app/anomaly/text_validation.py
        # for why the split matters. Wrapped because a geometry failure must
        # never cost the caller its OCR result.
        try:
            packaging_evidence = measure_alignment(lines)
        except Exception:
            packaging_evidence = {"skewSpreadDegrees": None, "linesMeasured": 0}

        # Logo similarity against our own reference crops. Returns nulls when
        # data/brands/ is empty, which is the honest answer for a brand we hold
        # no reference for — never "no match".
        try:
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
            # Computed from a stated shelf life ("best before 18 months from
            # manufacture") when the strip prints no expiry date. Kept out of
            # `exp_date` on purpose — see _derive_expiry.
            "exp_date_derived": exp_date_derived,
            "exp_date_basis": exp_date_basis,
            "confidence": confidence,
            "raw_text": raw_lines,
            "packaging_evidence": packaging_evidence,
        }

        if _allow_rotation:
            result = self._fill_from_rotations(image, result)
        return result

    # Fields worth a second look. Names are excluded on purpose: a name read off
    # a sideways pass is usually a fragment of the edge panel, and the whole
    # point of the retry is the batch/date block.
    _ROTATION_FIELDS = ("batch_number", "mfg_date", "exp_date")

    # Tried in this order, each only if something is still missing. Ordered by
    # what they were measured to recover, cheapest first — rotation fixes the
    # sideways panels, and the contrast pass is the only thing that recovered
    # med7's manufacturing date from under a fold and a highlight.
    #
    # COST. A pass is roughly 1.4s. Across the sample set the mean scan is
    # 1.71s and nine of twelve strips never retry at all, but a label that is
    # missing a field NO pass can recover pays for all three: med8 takes 5.2s
    # and still does not find its expiry. A strip with no printed expiry at all
    # (med3) also exhausts the list, because there is no way to tell "absent
    # from this label" from "not detected yet".
    #
    # That is within the backend's ML timeout and lands on the confirm step
    # rather than the verdict, so the 2s budget is untouched — but if scans ever
    # need to be faster, trimming this list is the first knob, and it costs
    # exactly the fields listed above.
    _RETRY_PASSES: ClassVar[list[Any]] = [
        lambda img: cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE),
        lambda img: cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE),
        emphasise_low_contrast_text,
    ]

    def _fill_from_rotations(
        self, image: np.ndarray | None, result: dict[str, Any]
    ) -> dict[str, Any]:
        """Read the label again sideways, but only when something is missing.

        Batch and date panels are routinely printed up the edge of the foil.
        Grouping now joins those panels correctly, but the reader still has to
        DETECT them first, and on some strips it only does so once the text is
        the right way up: med8's manufacturing date is invisible at 0 degrees
        and legible at 90.

        Conditional because it is not cheap — a pass costs about 1.4s, and doing
        three unconditionally would put every scan past the budget for no gain
        on the majority of strips, which resolve fully at 0 degrees and pay
        nothing here.

        Merging RESULTS rather than blocks is deliberate. Boxes from a rotated
        frame carry rotated coordinates, and line grouping now depends on that
        geometry being consistent; mixing frames would silently corrupt it.

        Only fields that came back empty are filled, so a rotated pass can add
        information but never overwrite what the upright read already found.
        """
        if image is None or not any(
            result.get(f) is None for f in self._ROTATION_FIELDS
        ):
            return result

        for build in self._RETRY_PASSES:
            missing = [f for f in self._ROTATION_FIELDS if result.get(f) is None]
            if not missing:
                break
            try:
                variant = build(image)
                if variant is None:
                    continue
                second = self.process_image(variant, _allow_rotation=False)
            except Exception:
                # A retry is a bonus pass. If one fails the caller still has
                # whatever the upright read found.
                logger.exception("ocr.retry_pass_failed")
                continue
            for field in missing:
                value = second.get(field)
                if value:
                    result[field] = value
                    result["confidence"][field] = second.get("confidence", {}).get(
                        field, 0.0
                    )
        return result

    # Two tiers, because a leading \b is unreliable on OCR text that has run
    # words together: "INCL. OF ALL TAXES" comes back as "ALLTAXES", where
    # \bTAXES\b cannot match and the fragment survived as a product name.
    #
    # Long, distinctive words therefore need only a CLOSING boundary — nothing
    # is named after them. Short ones keep both, since "RS" or "NET" can end a
    # real brand.
    _EXCLUDE_KEYWORDS = re.compile(
        r"(?:SCHEDULE|WARNING|PRESCRIPTION|CAUTION|INCLUSIVE|TAXES|RETAIL|EXPIRY|DIETARY|SUPPLEMENT|NUTRITIONAL|INGREDIENTS?|DOSAGE|STORAGE|COMPOSITION)\b"
        r"|\b(?:STORE|KEEP|PRICE|RS|MRP|B\.?NO|BATCH|LOT|MFG|MFD|MFR|EXP|LIC|NET|WT|QTY)\b",
        re.IGNORECASE,
    )

    # Sentence words. A product name is a name, not prose — "DOSAGE: Strategic
    # alliance with 10" arrived as a drug-name candidate and outscored the real
    # one.
    _PROSE_WORD = re.compile(
        r"\b(?:WITH|FOR|AND|THE|OF|IN|TO|BY|AS|PER|NOT|USE)\b", re.IGNORECASE
    )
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
    # A label followed by its value — "MFG:12", "B.NO.5", "M.R.P.₹272". The
    # value has to be a NUMBER: allowing a letter made this match hyphenated
    # brand names, and "DICEGO-CALPLUS" was thrown out as though it were a
    # label pair, which cost med8 its product name.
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
        if len(text) < 3 or re.fullmatch(
            r"[\d\s./%-]+(?:MG|MCG|G|ML|IU)?", text.upper()
        ):
            return 0.0
        # A strength is not a name. The scorer's own unit pattern allows only a
        # single trailing unit, so "50mg/500mg" — two of them — slipped through,
        # and on med12 it is printed larger than the brand and won on height.
        # _name_is_invalid already knows about repeated units, so it is reused
        # here rather than kept as a second, weaker copy.
        if self._STRENGTH_ONLY.fullmatch(text.upper()):
            return 0.0
        if self._PROSE_WORD.search(text):
            return 0.0
        # A composition line lists the salts the tablet contains. It is already
        # detected for the generic-name field; scoring never consulted it, so
        # "Metformin HCIIP" competed with the brand on med12 and won.
        if c.get("is_composition_text"):
            return 0.0
        # NOTE: sideways text is NOT excluded here, though it looks tempting.
        # The edge panels carry batch, dates and small print, so barring them
        # removes a lot of noise — but med2 prints "METRONIDAZOLE TABLETS"
        # vertically up the strip, and the rule cost more real names than it
        # saved. Measured: it dropped drug_name from 4 correct to 3.
        # Nothing on a strip is printed as a lowercase word except body text.
        # Brands are set in capitals or title case, so an all-lowercase run is a
        # fragment of something else — "natire", carved out of the Signature
        # graphic, outscored "GLIPVAS MET" four to one on height alone.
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
            # This text was already confidently identified as the active
            # ingredient/composition elsewhere. It's rarely also the brand name,
            # so it shouldn't win purely because drug_dict contains generic
            # names too. Downweight rather than drop it -- for single-ingredient
            # products sold under their generic name, it may legitimately be
            # the only good candidate.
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
            if (
                len(cleaned_t) > 2
                and not cleaned_t.isdigit()
                and cleaned_t.upper() not in seen
            ):
                seen.add(cleaned_t.upper())
                avg_conf = (
                    sum(b["conf"] for b in m["blocks"]) / len(m["blocks"])
                    if m["blocks"]
                    else 1.0
                )
                prominence = max(
                    (b.get("prominence", 1.0) for b in m["blocks"]), default=1.0
                )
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
                            1
                            for raw_line in raw_lines
                            if cleaned_t.upper() == raw_line.upper()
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
                            fuzz.ratio(cleaned_t, entity) >= 90
                            for entity, _ in ner_candidates
                        ),
                        "is_composition_text": is_composition_text,
                        "vertical": bool(m.get("vertical")),
                        "non_product_line": self._is_non_product_line(
                            cleaned_t, ner_candidates
                        ),
                        "near_corporate_context": self._has_corporate_context(
                            cleaned_t, raw_lines
                        ),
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
                (
                    score
                    for entity, score in ner_candidates
                    if fuzz.ratio(cleaned_t, entity) >= 90
                ),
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
                        1
                        for raw_value in raw_lines
                        if cleaned_t.upper() == raw_value.upper()
                    ),
                    "ner_score": ner_score,
                    "exact_ner": True,
                    "is_composition_text": False,
                    "non_product_line": False,
                    "near_corporate_context": self._has_corporate_context(
                        cleaned_t, raw_lines
                    ),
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
                        1
                        for raw_value in raw_lines
                        if cleaned_t.upper() == raw_value.upper()
                    ),
                    "ner_score": 0.8,
                    "exact_ner": False,
                    "is_composition_text": False,
                    "non_product_line": False,
                    "near_corporate_context": self._has_corporate_context(
                        cleaned_t, raw_lines
                    ),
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
        candidates.sort(
            key=lambda c: self._name_candidate_score(c, image_height), reverse=True
        )
        non_composition = [
            candidate
            for candidate in candidates
            if not candidate["is_composition_text"]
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
        """Return model-backed product candidates when an optional NER model exists."""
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
        # Passed by all three call sites but never read here. Left in place
        # rather than removed, in case it is the half-finished part of the name
        # work — but it should either be used or dropped from the signature.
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
            # A medicine name has a vowel. Without this the plain foil blister
            # — which carries a batch panel and nothing else, no brand printed
            # anywhere on it — came back named "BME", a fragment the reader
            # assembled from the surrounding print. Inventing a product name
            # for a strip that has none is worse than leaving the field blank
            # for the user to fill in, which Invariant I4 already asks them to
            # do for every field.
            or (bool(letters) and not re.search(r"[AEIOU]", letters))
            or bool(re.match(r"^(?:TO|BY|FROM|FOR|THE)\b", value.strip(), re.I))
            or cls._is_dosage_form_phrase(value)
            or bool(cls._LABEL_VALUE_RE.match(value.strip().upper()))
            # Parenthesised to match how Python already evaluates this (`and`
            # binds tighter than `or`) — the grouping is unchanged, just visible.
            or (bool(words) and all(word in cls._COMMON_NAME_WORDS for word in words))
            or (bool(words) and any(cls._is_corp_word(word) for word in words))
            or bool(
                re.fullmatch(
                    r"[\d\s./%-]*(?:MG|MCG|G|ML|IU)(?:[\d\s./%-]*(?:MG|MCG|G|ML|IU))*",
                    value.upper(),
                )
            )
        )

    # Only a strength, e.g. "50mg/500mg" or "10 MG". Narrower than
    # _name_is_invalid on purpose: that predicate also rejects hyphenated brand
    # names and corporate-looking words, and applying it wholesale to the
    # ranking demoted real names and let OCR fragments of the LOGO win instead
    # — the strength at least fails honestly.
    _STRENGTH_ONLY = re.compile(
        r"[\d\s./%-]*(?:MG|MCG|G|ML|IU)(?:[\d\s./%-]*(?:MG|MCG|G|ML|IU))*"
    )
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
                    strength_match.group(0).upper().replace(" ", "")
                    if strength_match
                    else None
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
                if (
                    len(cleaned) < 4
                    or self._is_excluded(cleaned)
                    or self._looks_mashed(cleaned)
                ):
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
                    strength_match.group(0).upper().replace(" ", "")
                    if strength_match
                    else None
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
        """Return nearby OCR text only for a plausible active ingredient entity."""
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
            if re.search(
                r"EXCIPIENT|COLOUR|COLOR|FLAVOUR|FLAVOR|Q\.S\b", context_text, re.I
            ):
                return None
            if self._is_dosage_form_phrase(line) or self._looks_mashed(line):
                continue
            strength_on_line = bool(self._STRENGTH_RE.search(line))
            strength_on_next = index + 1 < len(raw_lines) and bool(
                self._STRENGTH_RE.search(raw_lines[index + 1])
            )
            matches.append(
                (strength_on_line, strength_on_next, -len(line_clean), context_text)
            )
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

    # Two tiers again, for the same reason as _EXCLUDE_KEYWORDS: the reader runs
    # words together and a LEADING boundary cannot match inside the result.
    # "SIGNATURE PHYTOCHEMICAL INDUSTRIES" arrives as
    # "SIGNATURE PHYTOCHEMICALINDUSTRIES", where \bINDUSTRIES\b fails and the
    # real manufacturer was dropped before it could be scored at all.
    #
    # Long words need only a closing boundary — no company is named after the
    # inside of "LABORATORIES". Short ones keep both, since "CO" and "INC" occur
    # inside ordinary words constantly.
    _CORP_KEYWORDS = re.compile(
        r"(?:PHARMACEUTICALS?|LABORATORIES|INDUSTRIES|LIMITED|PHARMA|LABS|CORP)\b"
        r"|\b(?:PVT|LTD|INC|CO)\b",
        re.IGNORECASE,
    )
    _MFG_EXCLUDE = re.compile(
        r"\b(?:LIC|LIC\.NO|MFG\.LIC|EMAIL|CUSTOMERCARE|CUSTOMER|PLOT|ESTATE|REGISTERED|TRADE|REGD|HOUSE)\b",
        re.IGNORECASE,
    )

    # Quality marks, not companies. "(An ISO & GMP Certified Co.)" trails half
    # the manufacturer blocks in India and ends in "Co.", so it satisfies the
    # corporate-keyword test on its own — med10 came back with a manufacturer of
    # "AWHO-GMPCertifed Co".
    # Matched as SUBSTRINGS, without word boundaries, because the reader runs
    # these into their neighbours and misspells them — the real read was
    # "AWHO-GMPCertifed Co", where neither "GMP" nor "CERTIFIED" is a whole
    # word and "Certified" has lost a letter. They are distinctive enough that
    # a loose match costs nothing: no Indian pharmaceutical company is named
    # after the phrase that certifies it.
    _CERTIFICATION_PHRASE = re.compile(
        r"(?:WHO[\s\-]*GMP|GMP|CGMP|CERTIF|ACCREDIT|\bISO\s*\d*)",
        re.IGNORECASE,
    )

    # Reuses the same role words _clean_mfg_candidate already strips -- just keeps
    # the distinction between "who actually made it" and "who marketed/distributed
    # it" instead of discarding that signal.
    _MFG_ROLE_RE = re.compile(r"\b(?:MANUFACTURED|MFG|MFD)\b", re.IGNORECASE)
    _MKT_ROLE_RE = re.compile(r"\b(?:MARKETED|MKT)\b", re.IGNORECASE)

    # Deliberately near-exact. At looser thresholds the corporate suffixes do
    # all the work — "CALS LTD", a fragment of a name a price sticker covers,
    # scores 71 against "CIPLA LTD" purely on "LTD", while a genuinely correct
    # "Abbott India limited" scores 23. Only a near-whole-name match carries
    # information, and at 95 the three makers the reader was missing — Morepen,
    # Signature Phytochemical, Apple Formulations — each match at 100.
    KNOWN_MANUFACTURER_MIN = 95

    def _matches_known_manufacturer(self, text: str) -> bool:
        """Whether this reads as a company CDSCO has on record.

        A ranking signal only, and only ever a positive one. Absence means
        nothing: the registry lists makers whose samples have been tested, which
        is a small slice of the industry (Invariant I1 — this assists extraction
        and never reaches a verdict).
        """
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
        """Rank manufacturer candidates instead of taking whichever appears first.
        A label's topmost corp-keyword line is often the marketer or an address
        block, not the actual manufacturer."""
        if self._MFG_ROLE_RE.search(raw_text):
            role_weight = 1.0
        elif self._MKT_ROLE_RE.search(raw_text):
            role_weight = 0.4
        else:
            role_weight = 0.7

        score = conf * role_weight
        if self._matches_known_manufacturer(raw_text):
            score *= 3.0
        digit_ratio = (
            sum(ch.isdigit() for ch in raw_text) / len(raw_text) if raw_text else 0.0
        )
        if digit_ratio > 0.25:
            score *= 0.5  # reads more like an address/license block than a company name
        if raw_text.count(",") >= 3:
            score *= 0.7  # long comma-separated string -- likely a full postal address
        return score

    def _extract_mfg_name(
        self,
        lines: list[dict[str, Any]],
        blocks: list[dict[str, Any]],
        raw_lines: list[str],
    ) -> str | None:
        candidates = []  # (cleaned_text, conf, raw_text)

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
        # Deliberately _reconcile_with_raw_lines, NOT _refine_name -- the latter
        # snaps to drug_dict, which would be wrong for a company name.
        reconciled = self._reconcile_with_raw_lines(
            best_cleaned, raw_lines, conf=best_conf
        )

        # Re-checked AFTER reconciliation, because reconciliation substitutes a
        # different string and can hand back something that is no longer a
        # company at all: med11 passed validation as a full Morepen line and
        # came out the other side as "Dapaworth", the brand on the front of the
        # strip. Fall back to the validated value rather than trusting the swap.
        if self._is_company_name(reconciled):
            return reconciled
        return best_cleaned if self._is_company_name(best_cleaned) else None

    @classmethod
    def _is_company_name(cls, cleaned: str) -> bool:
        """Whether what survived cleaning still reads as a company.

        The corporate-keyword test used to run on the SOURCE LINE, but cleaning
        strips role prefixes and stray words, so the value that actually reached
        the user was often a fragment with no company marker left in it. Two
        real reads: "Calclum Carbonate", lifted out of a composition table, and
        "Dapaworth", which is the brand printed on the front of the strip.

        Naming the wrong company is not a small error on this screen. The
        manufacturer drives Zone 2's alert history, so a mistake here attributes
        another firm's regulatory record to whoever made the medicine in the
        user's hand — or clears them of one.
        """
        if not cleaned or len(cleaned) < 4:
            return False
        if cls._CERTIFICATION_PHRASE.search(cleaned):
            return False
        # NOTE: a fuzzy fallback on short tokens was tried here, to rescue
        # med10's "Apple Fomulations Pv LLId." where "Pvt Ltd" is damaged past
        # any literal match. It recognises "PV" as "PVT" — and also waves
        # through enough ordinary two-to-four letter words that wrong
        # manufacturers went from 2 to 6. Measured and reverted; a literal
        # suffix is the only reliable signal we have.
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

    # "BATCH" and "LOT" are usually followed by their own "No." — "BATCH NO.516-013",
    # "Batch No:RSR-2602". Matching only the word left "NO." sitting between the key
    # and the value, where it defeated the adjacency check and the real code was
    # skipped in favour of whatever the label said next.
    _BATCH_KEY = re.compile(
        r"\b(?:B\.?\s*NO\.?|(?:BATCH|LOT)(?:\s*(?:NO|NUMBER)\.?)?|B\.N\.)\b",
        re.IGNORECASE,
    )

    # Fallback for a bare "No." — the batch panel is often printed sideways up
    # the edge of a blister, and reading it rotated the leading "B" is the first
    # thing lost. The Sinarest sample comes back as "No.7250536 MFG DT.OCT.25",
    # with the digits perfectly legible and the key mangled.
    #
    # Accepting a bare "No." outright would be far worse than missing the batch.
    # That SAME strip carries "Mfg Lic.No.:1014", "Piot No.60" and "Tel. No.:
    # +91 (022) 6649 9100" — three numbers introduced exactly the same way, none
    # of them a batch. A confidently wrong batch number looks up a real row for
    # someone else's medicine, which is the one failure this product cannot have.
    #
    # So the fallback runs only when the strict key found nothing anywhere, and
    # is guarded twice over:
    _BARE_NO_KEY = re.compile(r"\bNOS?\.?\s*[:\-]?", re.IGNORECASE)
    # 1. What comes immediately before "No" — the qualifier that says which kind
    #    of number this is. Matched against the tail of the preceding text.
    _NO_QUALIFIER_EXCLUDE = re.compile(
        r"(?:LIC|LICENCE|LICENSE|PLOT|SR|SERIAL|REG|REGD|GST|FSSAI|TEL|PHONE|MOB|"
        r"CARE|CIN|PAN|D\.?L|M\.?L|H\.?S\.?N|UNIT|FLAT|GALA|SHOP|DOOR|ROOM|"
        r"HOUSE|SURVEY|KHASRA|WARD|BLOCK)\W{0,3}$",
        re.IGNORECASE,
    )
    # 2. Length. Weak evidence demands a value that at least looks like a batch
    #    code. Four, not five: the Dapaworth strip prints "No.5D36", and a
    #    five-character floor threw a real batch away. Four still rejects both
    #    address numbers on the samples ("Unit No.406", "Plot No. 34") and,
    #    together with the digit requirement below, the licence number 1014 is
    #    caught by the qualifier guard rather than by length.
    _BARE_NO_MIN_LEN = 4
    # The next-line path keeps the old floor of five. Its value is not beside
    # the key at all, so it is weaker evidence and has to clear a higher bar:
    # at four, a bare "2026" on the line under a batch key reads as a batch
    # rather than as the year it obviously is.
    _NEXT_LINE_MIN_LEN = 5
    # 3. Adjacency. The value has to be the very next token, not merely
    #    somewhere later on the line. Searching loosely reads
    #    "Piot No.60,Tuemlndustrial Estate" as batch "Tuemlndustrial": the real
    #    value is two characters, too short for the pattern, so the search runs
    #    on and lands in the address. Anchoring makes a short value fail
    #    outright, which is the correct outcome.
    _BATCH_VAL_ADJACENT = re.compile(r"^[\s:\-#]*([A-Z0-9\-/]{3,15})", re.IGNORECASE)

    # --- key and value printed apart -------------------------------------
    # Pre-printed labels often carry "B.No." with the code ink-jetted or
    # embossed somewhere else entirely, so the key and its value never share a
    # line and may not even be neighbours in reading order.
    #
    # Searching the whole label for "something batch-shaped" is obviously
    # dangerous, so it is allowed only when the label PROVES a batch exists (a
    # key was found) and only for tokens that cannot be anything else: mixed
    # letters and digits, which rules out dates, prices, quantities, phone
    # numbers and pack sizes in one stroke.
    #
    # The real safeguard is the last one — if two tokens qualify, we abstain.
    # Picking one of two candidates would be a coin toss over which medicine
    # the user is told about, and a wrong batch resolves to a real row for
    # someone else's drug. Missing it costs a manual entry.
    _ORPHAN_BATCH = re.compile(
        r"^[#:\s]*([A-Z0-9][A-Z0-9\-/]{4,14})[.,]?$", re.IGNORECASE
    )
    # A code stamped behind a marker symbol, e.g. "#VR061".
    _MARKED_BATCH = re.compile(r"#\s*([A-Z0-9][A-Z0-9\-/]{3,14})\b", re.IGNORECASE)
    _ORPHAN_EXCLUDE = re.compile(
        r"\b(?:MFG|MFD|EXP|LIC|MRP|RS|TABS?|TABLETS?|CAPS?|ML|MG|GM|BATCH|LOT|NO)\b",
        re.IGNORECASE,
    )

    # --- expiry stated as a shelf life ------------------------------------
    # Supplements and many OTC packs print no expiry date at all, only "Best
    # Before 18 months from the date of manufacture". The Tendoheal sample is
    # exactly this. The date is knowable, so compute it — but see
    # _derive_expiry for why it is returned separately rather than as exp_date.
    _SHELF_LIFE = re.compile(
        r"(?:BEST\s*BEFORE|EXPIRES?|EXPIRY|USE\s*BEFORE|BB)\D{0,12}?(\d{1,3})\s*MONTHS?"
        r"|(\d{1,3})\s*MONTHS?\s*FROM\s*(?:THE\s*)?(?:DATE\s*OF\s*)?"
        r"(?:MFG|MFD|MANUFACTUR\w*|PACKAGING|PKG)",
        re.IGNORECASE,
    )
    _MAX_SHELF_LIFE_MONTHS = 120
    # The key has to swallow its own "DATE", exactly as the batch key had to
    # swallow its "NO.". Left behind, "DATE" sits between the key and the
    # value: "MFG DATE12/2025" was read as the date "ATE12" — three letters and
    # two digits, which looks enough like "MAR-26" to reach the parser — and
    # med12's manufacturing date was lost.
    #
    # EXP also tolerates the reader splitting "EXPIRY" in two, which is how
    # "EXP IRYDATE:11/20" arrives.
    # The leading letter is allowed to be anything, because it is the character
    # the reader loses: med7's date comes back as "YFD.11/2023" once contrast
    # enhancement makes it visible at all — the value is perfect and the key has
    # a Y where the M should be. "FD"/"FG" followed by a date is distinctive
    # enough to carry the match on its own, and a word boundary keeps it from
    # firing mid-word.
    _MFG_KEY = re.compile(
        r"\b(?:MFG|MFD|MFR|[A-Z]F[GD])\.?\s*(?:DATE|DT)?\.?\s*[:\-]?", re.IGNORECASE
    )
    _EXP_KEY = re.compile(
        r"(?:EXP(?:\s*IRY)?|EXPIRY)\.?\s*(?:DATE|DT)?\.?\s*[:\-]?", re.IGNORECASE
    )

    # A date printed after a marker symbol, e.g. "$ 03/26". Bottles carry a
    # legend rather than labelled dates — see _stamped_dates.
    #
    # The marker must be one of a small set of distinctive glyphs, not any
    # punctuation. Accepting punctuation generally pulled in "water(1:20)" — a
    # dilution ratio the reader renders as "water(1.20)", which parses happily
    # as January 2020 — and a third candidate is enough to make the method
    # abstain. Legends are printed with glyphs that stand out from the text
    # precisely so a reader can pick them out; brackets and full stops do not.
    _STAMPED_DATE = re.compile(r"[$¥￥€£₹#*@§](\s*\d{1,2}\s*[/.\-]\s*\d{2,4})")
    _LIC_KEY = re.compile(r"\b(?:LIC|LIC\.NO|MFG\.LIC)\b", re.IGNORECASE)

    _DATE_VAL_PATTERN = re.compile(
        r"([A-Z]{3}[\.\-/\s]?\d{2,4}|\d{1,2}[\.\-/\s]\d{1,2}[\.\-/\s]\d{2,4}|\d{1,2}[\.\-/\s]\d{2,4})",
        re.IGNORECASE,
    )
    _BATCH_VAL_PATTERN = re.compile(r"([A-Z0-9\-/]{3,15})", re.IGNORECASE)
    # Label text that follows a batch value and must be cut away.
    #
    # Every alternative is CLOSED with \b and none is opened with one. Both
    # halves of that are load-bearing, in opposite directions:
    #
    #   closing \b — without it "RS" matched inside the batch "RSR-2602" and
    #   deleted the entire value, and any real code beginning MAX/PER/EXP/MFG/
    #   TAB would have gone the same way.
    #
    #   no opening \b — strips print this text hard against the code, with no
    #   boundary to find: "FH-1145M.R.P.R", "1145MAX.RETAIL". Requiring one
    #   here would leave the price stuck to the batch number.
    #
    # So a noise word is one that ENDS cleanly, wherever it begins.
    _NOISE_CUTOFF = re.compile(
        r"(?:M\.?\s*R\.?\s*P\b|MAX\b|RETAIL\b|PRICE\b|RS\b\.?|MFG\b"
        r"|EXP\b|INCL\b|TAXES\b|PER\b|TABS?\b).*",
        re.IGNORECASE,
    )

    # A zero flanked by letters is the letter O, and an O flanked by digits is a
    # zero. Both sides must agree before anything changes: "VR061" keeps its
    # zero (a letter on one side, a digit on the other, so genuinely ambiguous),
    # while "A0T-8001" becomes "AOT-8001", which is what the strip says.
    #
    # Worth doing because a batch number is looked up VERBATIM — one wrong
    # character and a recalled batch reports as not being in the registry.
    _OCR_ZERO_FOR_O = re.compile(r"(?<=[A-Z])0(?=[A-Z])")
    _OCR_O_FOR_ZERO = re.compile(r"(?<=[0-9])O(?=[0-9])")

    def _clean_batch_val(self, batch_raw: str) -> str:
        batch_raw = self._OCR_ZERO_FOR_O.sub("O", batch_raw.upper())
        batch_raw = self._OCR_O_FOR_ZERO.sub("0", batch_raw)
        batch_clean = batch_raw.strip(" :.-_")
        batch_clean = re.sub(
            r"(?:M|MR|MRP|RS|M\.R\.P)$", "", batch_clean, flags=re.IGNORECASE
        )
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
                    # Anchored, not searched. Loose searching reads
                    # "B.No. 12, Tuem Industrial Estate" as batch "Industrial":
                    # the real value is too short for the pattern, so the search
                    # runs past it and into the address.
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

        return batch_number, mfg_date, exp_date

    def _merge_split_batch(self, batch_number: str, lines: list[dict[str, Any]]) -> str:
        """Rejoin a batch code the reader broke into pieces.

        Real case this exists for: the reader boxes "B.No. AM8250" and "05"
        separately, extraction sees only the first, and the code that reaches
        the registry is a truncated prefix that matches nothing.

        The hard part is telling a genuine continuation from the label text
        printed straight after the code, because Indian strips run them
        together and the reader reproduces that faithfully. med3 is read as
        "B.No FH-1145M.R.P.R" — no space at all — so the naive continuation of
        "FH-1145" is "FH-1145M", where the M opens "M.R.P." and belongs to the
        price.

        So a candidate is not accepted on shape alone. It goes back through the
        SAME cleanup that produced the original value, and only counts if it is
        still longer afterwards. That keeps one definition of "trailing label
        noise" instead of two that drift apart — the earlier version carried
        its own suffix list, which had MRP but not a bare M, and so re-attached
        the very character the cleanup had just removed.

        Two different continuations means no merge. A batch number is looked up
        verbatim, so a wrong one reports `not_in_registry` for a medicine that
        is genuinely recalled — silently, because the screen looks the same
        either way. The truncated value at least fails honestly.
        """
        prefix = batch_number.upper()
        # `+` not `*`: only a real extension is worth considering.
        pattern = re.compile(re.escape(prefix) + r"[A-Z0-9\-/]+")

        candidates: set[str] = set()
        for line in lines:
            for match in pattern.finditer(line["text"].upper()):
                cleaned = self._clean_batch_val(
                    self._NOISE_CUTOFF.sub("", match.group(0))
                )
                if cleaned.startswith(prefix) and len(cleaned) > len(prefix):
                    candidates.add(cleaned)

        return candidates.pop() if len(candidates) == 1 else batch_number

    def _batch_from_next_line(self, text: str) -> str | None:
        """Value on the line after the key — common when the code is ink-jetted.

        Weaker evidence than a value sitting beside the key, so it is held to a
        shape: long enough, and containing a digit. Without that, "B.No#"
        followed by the product name returns "Dettol" as a batch number, and
        followed by "500 Tablets" returns "500". Every real batch code we have
        seen — 7250536, AM825005, FH-1145 — clears this easily.
        """
        if self._ORPHAN_EXCLUDE.search(text):
            return None
        match = self._BATCH_VAL_ADJACENT.match(self._NOISE_CUTOFF.sub("", text.strip()))
        if not match:
            return None
        candidate = self._clean_batch_val(match.group(1))
        if len(candidate) < self._NEXT_LINE_MIN_LEN or not any(
            c.isdigit() for c in candidate
        ):
            return None
        return candidate

    def _is_date_legend(self, text: str) -> bool:
        """Whether a line NAMES the date fields rather than carrying their values.

        "Mfg. Date ($) & Expiry Date (Y), see coding on pack" mentions both, and
        neither is followed by a date. Without this the expiry key on that line
        reaches forward to the next line and claims the stamped manufacturing
        date, so the strip ends up with the same value in both fields.

        A line that names both dates at once is a legend; a real label prints
        one key beside one value.
        """
        return bool(
            re.search(r"SEE\s*CODING|ON\s*PACK", text, re.IGNORECASE)
            or (self._MFG_KEY.search(text) and self._EXP_KEY.search(text))
        )

    def _stamped_dates(
        self, lines: list[dict[str, Any]], mfg_date: str | None, exp_date: str | None
    ) -> tuple[str | None, str | None]:
        """Recover dates a label states through a symbol legend.

        The Dettol bottle prints no labelled dates at all. Its label reads "For
        B. No.(#), MRP (Inclusive of all taxes), Mfg. Date ($) & Expiry Date
        (Y), see coding on pack", and "$ 03/26" and "Y 08/29" are stamped below.

        Which symbol means which is NOT taken from the legend. That line is
        small print the reader mangles — it comes back as "Date {$) &Exp iry
        Date]see coding on pack" — and a symbol convention learned from one
        brand would not travel to the next. The dates are ordered instead:
        manufacture precedes expiry on every medicine ever made.

        Fires only when exactly two stamped dates are found, so there is never
        a choice to get wrong, and never overwrites a date that was read from a
        proper MFG/EXP key.
        """
        if mfg_date and exp_date:
            return mfg_date, exp_date

        found: list[str] = []
        for line in lines:
            for match in self._STAMPED_DATE.finditer(line["text"]):
                # Parsed rather than pattern-matched, so a price like "Rs.34.72"
                # is rejected on the month being out of range.
                parsed = self._clean_date_string(match.group(1))
                if parsed and parsed not in found:
                    found.append(parsed)

        if len(found) != 2:
            return mfg_date, exp_date

        earlier, later = sorted(found, key=lambda d: (d.split("/")[1], d.split("/")[0]))
        return (mfg_date or earlier), (exp_date or later)

    def _has_batch_key(self, lines: list[dict[str, Any]]) -> bool:
        """Whether the label says a batch number exists, wherever its value is."""
        return any(self._BATCH_KEY.search(line["text"]) for line in lines)

    def _orphan_batch(
        self, lines: list[dict[str, Any]], mfg_date: str | None, exp_date: str | None
    ) -> str | None:
        """Find a batch code printed away from its "B.No." key.

        Only reached when a batch key was found but had no value beside it, so
        we know the label carries a batch somewhere. Returns None unless
        EXACTLY ONE token on the whole label could be it — with two candidates
        a guess is a coin toss over which medicine the user is told about, and
        the wrong one resolves to a real alert for someone else's drug.
        """
        seen: set[str] = set()
        marked: set[str] = set()
        for line in lines:
            text = line["text"].strip()
            if self._ORPHAN_EXCLUDE.search(text):
                continue

            # Marked codes are searched for anywhere on the line, because the
            # stamp shares a line with the price it was printed beside:
            # "#VR061  159.37". Requiring the code to be the whole line missed
            # it entirely.
            for stamp in self._MARKED_BATCH.finditer(text):
                stamped = self._clean_batch_val(stamp.group(1))
                if any(c.isdigit() for c in stamped) and any(
                    c.isalpha() for c in stamped
                ):
                    marked.add(stamped.upper())

            match = self._ORPHAN_BATCH.match(text)
            if not match:
                continue
            candidate = self._clean_batch_val(match.group(1))
            # A code printed behind a marker symbol. Bottles and cartons often
            # carry a legend instead of the values — the Dettol label reads
            # "For B. No.(#), MRP (Inclusive of all taxes), Mfg. Date ($) &
            # Expiry Date (Y), see coding on pack", with "#VR061" stamped
            # further down. The symbol is the label telling us which token it
            # means, so it outranks an unmarked one.
            #
            # Read from the VALUE rather than the legend on purpose: the legend
            # is small print that the reader mangles — that line came back as
            # "Fr B No.[1.MRP nclusveof ll taxes].Mg" — while the stamped code
            # is large and clean.
            if self._MARKED_BATCH.search(text):
                marked.add(candidate.upper())
            # Mixed letters and digits. A pure number is a price, a pack size,
            # a pin code or a date; a pure word is a word.
            if not (
                any(c.isdigit() for c in candidate)
                and any(c.isalpha() for c in candidate)
            ):
                continue
            if candidate.upper() in {
                (mfg_date or "").upper(),
                (exp_date or "").upper(),
            }:
                continue
            seen.add(candidate.upper())

        # A single marked code wins outright. Without this the Dettol bottle
        # abstains: its label also carries a toll-free number, a PWM
        # registration and a licence number, all batch-shaped, so the
        # ambiguity rule fires even though the label pointed straight at one.
        if len(marked) == 1:
            return marked.pop()
        return seen.pop() if len(seen) == 1 else None

    def _derive_expiry(
        self, lines: list[dict[str, Any]], mfg_date: str | None
    ) -> tuple:
        """Compute an expiry from a stated shelf life, e.g. "18 months from mfg".

        Returned SEPARATELY from `exp_date`, never merged into it. `exp_date`
        means "the expiry printed on this strip", and Zone 4's check is worded
        "Printed expiry date has not passed" — quietly filling it with a
        computed value would make that sentence false, and would have the user
        confirm a date that is nowhere on the packaging (Invariant I4).

        The basis string travels with it so the UI can say where the date came
        from instead of presenting arithmetic as something it read.
        """
        # `_clean_date_string` hands back whatever dateparser gave it, which is
        # not guaranteed to be a string. Arithmetic on a manufacturing date we
        # cannot read is how an invented expiry would reach the screen.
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
        """Last resort: a "No." with no "B" in front of it.

        Deliberately a SECOND PASS rather than another branch inside the main
        loop. Run inline, a bare "No." on an early line would beat a proper
        "B.No." further down the strip purely because of reading order — the
        strict key has to win wherever it appears, so it gets the whole label
        to itself first.

        See _BARE_NO_KEY for why this is guarded rather than simply allowed.
        """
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
            # A digit is required, same as the next-line path. A bare "No." is
            # the weakest key we accept, and on a garbled line it happily
            # matched a run of letters — the Dettol bottle came back with a
            # batch number of "tforuseroudyese", which then blocked the orphan
            # search from finding the real code printed further down the label.
            if len(candidate) >= self._BARE_NO_MIN_LEN and any(
                c.isdigit() for c in candidate
            ):
                return candidate
        return None


_engine = MedicineOCREngine()


def extract_medicine_info(
    input_source: str | bytes | np.ndarray, debug: bool = False
) -> dict[str, Any]:
    return _engine.process_image(input_source, debug=debug)
