"""clean_csv.py - the command line for the data cleaner.

    python clean_csv.py data.csv --client rahim      use clients/rahim.json
    python clean_csv.py data.xlsx --client rahim     Excel works too
    python clean_csv.py data.csv                     detect the built-in type
    python clean_csv.py data.csv --type sales        force a built-in type

The program itself lives in src/cleaner/. This small file only starts it, and keeps
the old way of working (python clean_csv.py ..., import clean_csv) alive.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from cleaner import api as _api  # noqa: E402
from cleaner.cli import main  # noqa: E402

globals().update({name: getattr(_api, name) for name in _api.__all__})

if __name__ == "__main__":
    main()
