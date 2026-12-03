"""Pure-Python reference version (cross-check only). Run in order:  python run_all.py   (or: python run_all.py 3  to start at step 3)"""
import runpy
import sys
from pathlib import Path

STEPS = ["01_download_data.py", "02_lst_and_indices.py", "03_landcover_classification.py",
         "04_change_detection.py", "05_ward_statistics.py", "06_regression_ols_gwr.py",
         "07_hotspots_gistar.py", "08_validation.py", "09_make_figures.py", "10_qgis_styles.py"]

if __name__ == "__main__":
    here = Path(__file__).parent
    sys.path.insert(0, str(here))
    start = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    for step in STEPS[start - 1:]:
        print(f"\n=== {step} ===")
        runpy.run_path(str(here / step), run_name="__main__")
