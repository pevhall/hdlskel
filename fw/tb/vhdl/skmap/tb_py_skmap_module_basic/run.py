from pathlib import Path

from tbskel.cocotb_run import parse_run_args, run_cocotb

# the plain skhd_skmap_module entity of the library, simulated on its own without a
# recipe behind it: the generics are the ones below and the cocotb test knows no
# register of the design, it only checks the head (test_skmap_module.py)
description = \
    "Skmap module entity test bench: analyse the design with hdldepends and "   \
    "run the cocotb test with the cocotb runner"

args = parse_run_args(description)

script_dir = Path(__file__).resolve().parent
# the project config is at the repository root, reached from the directory of
# this script so the run does not depend on the current directory
root_dir   = script_dir.parents[4]

# SKMAP_VERSION and SKMAP_CHECKSUM are part of the module head, so the entity
# needs them; the test reads the head from the design and does not know any
# register of it (see test_skmap_module.py), so any value fits
generics = {
    "SKMAP_ID"         : "ABCDEFGH",
    "SKMAP_VERSION"    : 1,
    "SKMAP_CHECKSUM"   : 0,
    "SKMAP_VER_MAJOR"  : 5,
    "SKMAP_VER_MINOR"  : 6,
    "BASE_ADDR"        : 0,
    "RAMFACE_ADDR_W"   : 8,
    "RAMFACE_DATA_W"   : 32,
    "REGS_VAR_LEN"     : 8,
}

run_cocotb(
    script_dir    = script_dir,
    test_module   = 'test_skmap_module',
    args          = args,
    lookup_config = root_dir/'hdldepends.toml',
    top_entity    = 'skhd_skmap_module',
    generics      = generics,
)
