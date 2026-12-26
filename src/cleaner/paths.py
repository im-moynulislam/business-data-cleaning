"""Where the program keeps its folders. Tests change these two values."""

from pathlib import Path

# the project folder: the one that holds clean_csv.py, app.py, clients/ and output/.
# When the package is installed somewhere else (pip install .), the folder you work in is used.
_project = Path(__file__).resolve().parents[2]
BASE_DIR = _project if (_project / "pyproject.toml").exists() else Path.cwd()
CLIENTS_DIR = BASE_DIR / "clients"
