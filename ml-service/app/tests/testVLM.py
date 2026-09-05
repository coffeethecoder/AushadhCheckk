import json
import sys
import time
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
ML_SERVICE_ROOT = TEST_DIR.parent.parent

if str(ML_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_SERVICE_ROOT))

# Adjust import path if vlm.py is located elsewhere (e.g., app.vlm)
from app.vlm.imgvlm import extract_medicine_info_vlm


def run_test(target_image_path: Path):
    print(f"Testing VLM Extraction on: {target_image_path}")
    if not target_image_path.exists():
        print(f"Error: Target image file does not exist at {target_image_path}")
        return

    start_time = time.time()
    result = extract_medicine_info_vlm(str(target_image_path))
    elapsed_time = time.time() - start_time

    print("\n" + "=" * 50)
    print("          EXTRACTED VLM MEDICINE DATA          ")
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
    print("            VLM PACKAGING EVIDENCE           ")
    print("-" * 50)
    evidence = result.get("packaging_evidence", {})
    if evidence:
        for key, val in evidence.items():
            print(f"  {key:<28}: {val}")
    else:
        print("  N/A")

    print("\n" + "-" * 50)
    print("              RAW VLM TEXT LINES             ")
    print("-" * 50)
    raw_text = result.get("raw_text", [])
    if raw_text:
        for idx, line in enumerate(raw_text, start=1):
            print(f"  [{idx:02d}] {line}")
    else:
        print("  No raw text returned.")

    print("\n" + "=" * 50)
    print(f" Total VLM Latency: {elapsed_time:.3f} seconds")
    print("=" * 50)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        img_path = Path(sys.argv[1])
    else:
        img_path = ML_SERVICE_ROOT / "data" / "med6.jpeg"

    run_test(img_path)