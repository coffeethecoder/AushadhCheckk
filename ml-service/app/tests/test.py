import sys
from pathlib import Path

# import json
# import urllib.request
# from pathlib import Path

# output_path = Path("data/drug_dictionary.txt")
# output_path.parent.mkdir(parents=True, exist_ok=True)

# names = set()

# # 1. Fetch RxNav generic & brand terms
# print("Fetching RxNav display names...")
# try:
#     rx_url = "https://rxnav.nlm.nih.gov/REST/displaynames.json"
#     req = urllib.request.urlopen(rx_url)
#     rx_data = json.loads(req.read().decode("utf-8"))
    
#     rx_terms = {
#         name.upper().strip()
#         for name in rx_data.get("displayTermsList", {}).get("term", [])
#         if len(name) > 3
#     }
#     names.update(rx_terms)
#     print(f"Added {len(rx_terms)} RxNav entries.")
# except Exception as e:
#     print(f"Failed to fetch RxNav data: {e}")

# # 2. Fetch Indian Medicine Dataset brands
# print("Fetching Indian medicine brands...")
# try:
#     indian_url = "https://raw.githubusercontent.com/junioralive/Indian-Medicine-Dataset/main/DATA/indian_medicine_data.json"
#     req = urllib.request.urlopen(indian_url)
#     indian_data = json.loads(req.read().decode("utf-8"))
    
#     indian_terms = {
#         item["name"].upper().strip()
#         for item in indian_data
#         if isinstance(item, dict) and "name" in item and len(item["name"]) > 3
#     }
#     names.update(indian_terms)
#     print(f"Added {len(indian_terms)} Indian brand entries.")
# except Exception as e:
#     print(f"Failed to fetch Indian medicine dataset: {e}")

# # 3. Sort and write merged unique entries to disk
# sorted_names = sorted(list(names))

# with open(output_path, "w", encoding="utf-8") as f:
#     f.write("\n".join(sorted_names))

# print(f"\nSuccessfully wrote {len(sorted_names)} total unique entries to {output_path.resolve()}")

TEST_DIR = Path(__file__).resolve().parent
ML_SERVICE_ROOT = TEST_DIR.parent.parent

if str(ML_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_SERVICE_ROOT))

from app.ocr import extract_medicine_info

image_path = ML_SERVICE_ROOT / "data" / "med7.jpeg"

if not image_path.exists():
    print(f"Error: Image file does not exist at: {image_path}")
else:
    info = extract_medicine_info(str(image_path))
    print("\n--- Extracted Data ---")
    for key, value in info.items():
        print(f"{key}: {value}")