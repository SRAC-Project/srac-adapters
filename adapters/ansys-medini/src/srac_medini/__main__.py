"""Command-line entry point for the medini ReqIF adapter."""

import argparse
import json
from pathlib import Path

from .reqif import ReqifError, export_evidence


def main():
    parser = argparse.ArgumentParser(description="Convert a local ReqIF file to SRAC evidence")
    parser.add_argument("--input", type=Path, required=True, help="Plain .reqif XML export")
    parser.add_argument("--mapping", type=Path, required=True, help="JSON mapping of ReqIF types and fields")
    parser.add_argument("--source-kind", choices=("synthetic", "medini-export"), required=True)
    parser.add_argument("--output", type=Path, required=True, help="New evidence JSON file")
    args = parser.parse_args()
    try:
        if args.input.suffix.lower() != ".reqif":
            raise ReqifError("Input must be a plain .reqif file")
        evidence = export_evidence(args.input, args.mapping, args.source_kind)
        text = json.dumps(evidence, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        with args.output.open("x", encoding="utf-8", newline="\n") as output:
            try:
                output.write(text)
                output.flush()
            except (OSError, KeyboardInterrupt):
                output.close()
                args.output.unlink()
                raise
    except (OSError, ReqifError) as error:
        parser.exit(2, f"srac-medini: {error}\n")
    print(f"Wrote {len(evidence['items'])} item(s) and {len(evidence['relationships'])} relationship(s) to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
