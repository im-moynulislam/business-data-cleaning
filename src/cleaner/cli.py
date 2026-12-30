"""The command line."""

import argparse
import sys
from pathlib import Path

from cleaner.columns import detect_type
from cleaner.errors import CleanerError
from cleaner.io.merge import read_and_stack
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
    parser.add_argument("--also", action="append", default=[], metavar="FILE",
                        help="Another file to stack below the first one (use several times for several files)")
    parser.add_argument("--header-row", help='Row of the file that holds the column names, or "auto" to skip title lines')
    parser.add_argument("--delimiter", help="comma, semicolon, tab or pipe (default: detected)")
    parser.add_argument("--encoding", help="Text encoding (default: detected)")
    parser.add_argument("--profile", action="store_true",
                        help="Do not clean: study the file and write a profile report and suggested settings")
    args = parser.parse_args()

    try:
        label, settings = None, {}
        if args.client:
            label, settings = safe_client_name(args.client), load_client(args.client)
        options = dict(settings.get("read") or {})
        if args.header_row:
            options["header_row"] = "auto" if args.header_row == "auto" else int(args.header_row)
        if args.delimiter:
            options["delimiter"] = args.delimiter
        if args.encoding:
            options["encoding"] = args.encoding
        files = [args.input_file] + args.also
        if args.profile:
            from cleaner.profile import read_for_profile, write_profile
            df = read_for_profile(files, args.sheet, options)
            folder = write_profile(df, args.input_file, args.output_folder)
            for note in df.attrs.get("notes", []):
                print(f"Note: {note}")
            print(f"Profile report and suggested settings saved in: {Path(folder).resolve()}")
            return
        df = read_and_stack(files, args.sheet, options)
        if not args.client:
            label = args.type or detect_type(df.columns)
            settings = BUILT_IN[label]
            print(f"Using built-in type: {label}")
        elif options != (settings.get("read") or {}):
            settings = {**settings, "read": options}
        result = clean_file(args.input_file, settings, label, args.output_folder, df=df)
    except CleanerError as error:
        print(f"Error: {error}")
        sys.exit(1)
    except PermissionError as error:
        print(f"Error: No permission ({error}). Is the file open in Excel?")
        sys.exit(1)

    for note in result["notes"]:
        print(f"Note: {note}")
    for key, value in result["summary"].iloc[0].items():
        if key == "Notes":
            continue
        print(f"{key:>26}: {value}")
    print(f"\nReports saved in: {Path(result['folder']).resolve()}")
