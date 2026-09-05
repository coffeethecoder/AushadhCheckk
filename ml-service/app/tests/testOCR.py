import json
import sys
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
ML_SERVICE_ROOT = TEST_DIR.parent.parent

if str(ML_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_SERVICE_ROOT))

from app.ocr.field_extraction import extract_medicine_info

def run_test(target_image_path: Path):
    print(f"Testing OCR Extraction on: {target_image_path}")
    if not target_image_path.exists():
        print(f"Error: Target image file does not exist at {target_image_path}")
        return

    result = extract_medicine_info(str(target_image_path))

    print("\n" + "=" * 50)
    print("           EXTRACTED MEDICINE DATA           ")
    print("=" * 50)
    
    # Structured Field Output
    fields = [
        ("Drug Name", result.get("drug_name")),
        ("Generic Name / Composition", result.get("generic_name")),
        ("Manufacturer", result.get("mfg_name")),
        ("Batch Number", result.get("batch_number")),
        ("Mfg Date", result.get("mfg_date")),
        ("Exp Date", result.get("exp_date")),
        ("Derived Exp Date", result.get("exp_date_derived")),
        ("Derived Basis", result.get("exp_date_basis")),
    ]

    for label, val in fields:
        print(f"  {label:<28}: {val if val is not None else 'N/A'}")

    print("\n" + "-" * 50)
    print("               FIELD CONFIDENCES             ")
    print("-" * 50)
    confs = result.get("confidence", {})
    for key, conf_val in confs.items():
        print(f"  {key:<28}: {conf_val * 100:.1f}%")

    print("\n" + "-" * 50)
    print("               RAW OCR TEXT LINES            ")
    print("-" * 50)
    for idx, line in enumerate(result.get("raw_text", []), start=1):
        print(f"  [{idx:02d}] {line}")

    print("\n" + "=" * 50)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        img_path = Path(sys.argv[1])
    else:
        img_path = ML_SERVICE_ROOT / "data" / "med3.jpeg"

    run_test(img_path)