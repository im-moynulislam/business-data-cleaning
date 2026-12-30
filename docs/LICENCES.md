# Dependency Licences

Packages listed in `requirements.txt` and `requirements-dev.txt`. Licences below come strictly from installed package metadata (`importlib.metadata.metadata(pkg)`). Any package not installed in the checking environment is marked `unknown` rather than guessed.

## How This Was Checked
Checked on 2026-12-30, Python 3.12 (Linux), after `pip install -r requirements-dev.txt`. The value shown is
`License-Expression`, else the licence classifier, from `importlib.metadata.metadata(package)`. Versions on your
computer may differ. This lists what the metadata says; it is not legal advice.

## Runtime (`requirements.txt`)
| Package | Version checked | Licence (from metadata) |
| --- | --- | --- |
| `pandas` | 3.1.2 | BSD-3-Clause |
| `numpy` | 2.6.0 | BSD-3-Clause AND 0BSD AND MIT AND CC0-1.0 |
| `openpyxl` | 3.1.5 | MIT License |
| `xlsxwriter` | 3.3.7 | BSD-2-Clause |
| `phonenumbers` | 9.0.46 | Apache-2.0 |
| `streamlit` | 1.69.0 | Apache-2.0 |
| `python-calamine` | 0.12.0 | MIT |
| `msoffcrypto-tool` | 6.1.2 | MIT License |

## Development (`requirements-dev.txt`)
| Package | Version checked | Licence (from metadata) |
| --- | --- | --- |
| `pytest` | 9.2.0 | MIT |
| `pyflakes` | 4.1.0 | MIT License |
| `odfpy` | 1.4.1 | Apache Software License |
