#!/usr/bin/env python3

import argparse
from pathlib import Path
from datetime import datetime
from typing import Literal

from skmap.code_generator_vhdl import generate_vhdl_module

def parse_args():
    parser = argparse.ArgumentParser(
        description="Parse a skmap module recipe file and generate skmap module"
    )
    parser.add_argument(
        "recipe_file",
        type=Path,
        help="Path to skmap recipe file"
    )
    parser.add_argument(
        "vhdl_file",
        type=Path,
        help="Path to VHDL file to generate"
    )
    parser.add_argument(
        "--ports-use-basic-types",
        action="store_true",
        help="generate the module ports with the plain std_logic[_vector] view "
             "of every value instead of the typed one (the former "
             "fw_opts.ports_use_basic_types option of the recipe file)"
    )
    return parser.parse_args()


def main():
    args = parse_args()
    generate_vhdl_module(args.recipe_file, args.vhdl_file, args.ports_use_basic_types)

if __name__ == '__main__':
    main()
