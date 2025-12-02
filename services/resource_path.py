# services/resource_path.py

import os
import sys

def resource_path_in_data(filename: str) -> str:
    """
    Given “theme.json” or “autotrade_settings.json”, returns the absolute path
    under the “data/” folder—whether we are running in dev mode or from a PyInstaller bundle.

    Usage:
      path = resource_path_in_data("theme.json")
      with open(path) as f: …
    """
    # 1) If running from a PyInstaller bundle, sys._MEIPASS is set to the
    #    extracted temp folder where all bundled files live.
    if getattr(sys, "frozen", False):
        base_dir = sys._MEIPASS
    else:
        # 2) Otherwise, we are in “dev” mode: use the directory where this file lives,
        #    then go up to the project root, then into “data/”.
        base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    return os.path.join(base_dir, "data", filename)
