"""Command line interface. Credentials are read only from the environment."""
import argparse
import json
import os
import sys
from pathlib import Path

from .client import JamaClient
from .exporter import (build_package, collect, compare_packages, json_bytes,
                       validate_mapping, verify_package, write_package)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("export", "demo"):
        command = commands.add_parser(name)
        command.add_argument("--instance", required=True, help="Jama root URL, without /rest/v1")
        command.add_argument("--project", required=True)
        command.add_argument("--baseline")
        command.add_argument("--mapping", required=True)
        command.add_argument("--output", required=True)
        if name == "demo":
            command.add_argument("--capture", required=True, help="Synthetic capture JSON")
        else:
            command.add_argument("--page-size", type=int, default=50)
    verify = commands.add_parser("verify")
    verify.add_argument("directory")
    compare = commands.add_parser("compare")
    compare.add_argument("before")
    compare.add_argument("after")
    args = parser.parse_args(argv)
    try:
        if args.command == "verify":
            evidence = verify_package(args.directory)
            print(f"Integrity verified: {len(evidence['records'])} records")
        elif args.command == "compare":
            print(json_bytes(compare_packages(args.before, args.after)).decode("utf-8"), end="")
        else:
            mapping = validate_mapping(json.loads(Path(args.mapping).read_text(encoding="utf-8")))
            if args.command == "demo":
                capture = json.loads(Path(args.capture).read_text(encoding="utf-8"))
            else:
                client = JamaClient(args.instance, os.environ.get("JAMA_ACCESS_TOKEN"), args.page_size)
                capture = collect(client, args.project, args.baseline)
            artifacts = build_package(capture, args.instance, args.project, mapping,
                                      baseline_id=args.baseline,
                                      origin="synthetic" if args.command == "demo" else "live")
            write_package(args.output, artifacts)
            print("Wrote " + args.output)
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("Jama adapter failed: " + str(error), file=sys.stderr)
        return 1
