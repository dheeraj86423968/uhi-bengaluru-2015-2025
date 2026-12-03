"""Run the whole QGIS pipeline in order (with the Python that ships with QGIS):

    "C:\\Program Files\\QGIS 4.4.0\\bin\\python-qgis.bat" scripts\\run_all.py        # all steps
    "C:\\Program Files\\QGIS 4.4.0\\bin\\python-qgis.bat" scripts\\run_all.py 9      # start at step 9
"""
import runpy
import sys
from pathlib import Path

STEPS = ["01_study_area_and_data.py", "02_lst_and_indices.py", "03_landcover_classification.py",
         "04_change_detection.py", "05_ward_statistics.py", "06_regression_ols_gwr.py", "07_hotspots_gistar.py",
         "08_validation.py", "09_qgis_project.py", "10_map_layouts.py", "11_compare_with_python_reference.py",
         "12_build_presentation.py"]

if __name__ == "__main__":
    here = Path(__file__).parent
    sys.path.insert(0, str(here))
    start = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    for step in STEPS[start - 1:]:
        print(f"\n=== {step} ===", flush=True)
        runpy.run_path(str(here / step), run_name="__main__")
    if start <= len(STEPS):  # second version of the deck: every figure exported directly from QGIS
        print("\n=== 12_build_presentation.py --qgis-charts ===", flush=True)
        sys.argv = [sys.argv[0], "--qgis-charts"]
        runpy.run_path(str(here / "12_build_presentation.py"), run_name="__main__")
