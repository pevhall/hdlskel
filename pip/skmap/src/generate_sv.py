#!/usr/bin/env python3

import argparse
from pathlib import Path

from skmap.code_generator_sv import generate_sv_module

def parse_args():
    parser = argparse.ArgumentParser(
        description="Parse a skmap module recipe file and generate a system verilog skmap module"
    )
    parser.add_argument(
        "recipe_file",
        type=Path,
        help="Path to skmap recipe file"
    )
    parser.add_argument(
        "sv_file",
        type=Path,
        help="Path to system verilog file to generate"
    )
    return parser.parse_args()


def main():
    args = parse_args()
    generate_sv_module(args.recipe_file, args.sv_file)

if __name__ == '__main__':
    main()
