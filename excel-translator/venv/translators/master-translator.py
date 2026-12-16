"""Backward-compatible wrapper around the shared SQL injector."""

import sys

from sql_injector import inject_dataframe_to_db, load_extractor_spec


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: python master-translator.py <input.xlsx> <output.db>")
        sys.exit(1)
    spec = load_extractor_spec("master")
    inject_dataframe_to_db(spec, sys.argv[1], sys.argv[2])


if __name__ == "__main__":
    main()