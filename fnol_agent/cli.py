from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .agent import process_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Process FNOL insurance claim documents.")
    parser.add_argument("input", help="TXT/PDF file or folder containing TXT/PDF files.")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON output.")
    parser.add_argument("--output", help="Optional path to write JSON output.")
    args = parser.parse_args()

    input_path = Path(args.input)
    result = process_input(input_path)
    output = json.dumps(result, indent=2 if args.pretty else None, ensure_ascii=False)

    if args.output:
        Path(args.output).write_text(output, encoding="utf-8")
    else:
        print(output)


def process_input(path: Path) -> dict[str, Any] | list[dict[str, Any]]:
    if path.is_dir():
        results = []
        for document in sorted(path.iterdir()):
            if document.suffix.lower() in {".txt", ".pdf"}:
                result = process_path(document)
                result["sourceDocument"] = str(document)
                results.append(result)
        return results
    result = process_path(path)
    if path.is_file():
        result["sourceDocument"] = str(path)
    return result


if __name__ == "__main__":
    main()
