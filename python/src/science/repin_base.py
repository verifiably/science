"""Explicit offline maintenance outside the Science command and session surfaces."""
from __future__ import annotations

import argparse
import sys
from hashlib import sha256
from pathlib import Path

from beliefs.permit import Authority, WritePermit
from beliefs.root import apply_base_repin, prepare_base_repin

from science.config import _checked_path, load_repin_config


def main() -> int:
    parser = argparse.ArgumentParser(prog="science-repin-base", allow_abbrev=False)
    commands = parser.add_subparsers(dest="phase", required=True)
    for phase in ("prepare", "apply"):
        sub = commands.add_parser(phase, allow_abbrev=False)
        sub.add_argument("--config", required=True, type=Path)
        sub.add_argument("--actor", required=True)
        if phase == "apply":
            sub.add_argument("--request", required=True, type=Path)
            sub.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        authority = Authority(WritePermit(frozenset(), frozenset({"lifecycle"})), args.actor)
        config = load_repin_config(args.config)
        if args.phase == "prepare":
            data = prepare_base_repin(**vars(config), authority=authority)
            print(f"request sha256 {sha256(data).hexdigest()}", file=sys.stderr)
        else:
            request = _checked_path(args.request, file=True).read_bytes()
            data = apply_base_repin(**vars(config), authority=authority,
                                    request=request, sha256=args.sha256)
        if sys.stdout.buffer.write(data) != len(data):
            raise OSError("incomplete output")
        sys.stdout.buffer.flush()
    except Exception as caught:
        print(f"{args.phase} failed for {args.config}: {caught}", file=sys.stderr)
        return 1
    return 0
