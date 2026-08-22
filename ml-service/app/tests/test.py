import sys
from pathlib import Path

""" import json
import urllib.request
from pathlib import Path

output_path = Path("data/drug_dictionary.txt")
output_path.parent.mkdir(parents=True, exist_ok=True)

url = "https://rxnav.nlm.nih.gov/REST/displaynames.json"
req = urllib.request.urlopen(url)
data = json.loads(req.read().decode("utf-8"))

names = sorted(list(set(
    name.upper().strip()
    for name in data.get("displayTermsList", {}).get("term", [])
    if len(name) > 3
)))

with open(output_path, "w", encoding="utf-8") as f:
    f.write("\n".join(names))

print(f"Wrote {len(names)} entries to {output_path.resolve()}") """

TEST_DIR = Path(__file__).resolve().parent
ML_SERVICE_ROOT = TEST_DIR.parent.parent

if str(ML_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_SERVICE_ROOT))

from app.ocr import extract_medicine_info

image_path = ML_SERVICE_ROOT / "data" / "med3.jpeg"

if not image_path.exists():
    print(f"Error: Image file does not exist at: {image_path}")
else:
    info = extract_medicine_info(str(image_path))
    print("\n--- Extracted Data ---")
    for key, value in info.items():
        print(f"{key}: {value}")