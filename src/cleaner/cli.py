"""The command line."""

import argparse
import sys

from cleaner.columns import detect_type
from cleaner.errors import CleanerError
from cleaner.io.readers import read_table
from cleaner.pipeline import clean_file
from cleaner.settings.builtin import BUILT_IN
from cleaner.settings.load import load_client, safe_client_name


def main():
    parser = argparse.ArgumentParser(description="Clean a CSV or Excel file using a client's settings.")
    parser.add_argument("input_file", help="Path to the .csv or .xlsx file")
    parser.add_argument("output_folder", nargs="?", default="output",
                        help="Folder for the reports (default: output)")
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--client", help="Name of a settings file in the clients folder")
    which.add_argument("--type", choices=list(BUILT_IN), help="Use a built-in file type")
    parser.add_argument("--sheet", help="Excel sheet name (default: the first sheet)")
    args = parser.parse_args()

    try:
        df = read_table(args.input_file, args.sheet)
        if args.client:
            label, settings = safe_client_name(args.client), load_client(args.client)
        else:
            label = args.type or detect_type(df.columns)
            settings = BUILT_IN[label]
            print(f"Using built-in type: {label}")
        result = clean_file(args.input_file, settings, label, args.output_folder, df=df)
    except CleanerError as error:
        print(f"Error: {error}")
        sys.exit(1)
    except PermissionError as error:
        print(f"Error: No permission ({error}). Is the file open in Excel?")
        sys.exit(1)

    for key, value in result["summary"].iloc[0].items():
        print(f"{key:>26}: {value}")
    print(f"\nReports saved in: {result['folder']}")
