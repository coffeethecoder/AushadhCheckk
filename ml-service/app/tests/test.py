import sys
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
ML_SERVICE_ROOT = TEST_DIR.parent.parent

if str(ML_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_SERVICE_ROOT))

from app.ocr import extract_medicine_info

image_path = ML_SERVICE_ROOT / "data" / "med1.jpeg"

if not image_path.exists():
    print(f"Error: Image file does not exist at: {image_path}")
else:
    info = extract_medicine_info(str(image_path))
    print("\n--- Extracted Data ---")
    for key, value in info.items():
        print(f"{key}: {value}")