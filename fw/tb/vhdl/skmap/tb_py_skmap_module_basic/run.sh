#!/usr/bin/env sh

SCRIPT_DIR=$(realpath -e -- "$(dirname -- "$0")")

mkdir -p $SCRIPT_DIR/build
cd $SCRIPT_DIR/build

TOP=skmap_module

# the project config is at the root of the repository (this script runs its
# commands from the build directory, hence the path relative to the script)
hdldepends $SCRIPT_DIR/../../../../../hdldepends.toml --top-entity=$TOP --top-vhdl-lib=hdlskel -o compile-order-paths compile_order.txt

export PYTHONPATH="$PYTHONPATH:$SCRIPT_DIR"

# SKMAP_VERSION and SKMAP_CHECKSUM are part of the module head, so the entity
# needs them; this test bench reads the head from the design and does not know
# any register of it (see test_skmap_module.py), so any value fits
hdlworkflow --work=hdlskel nvc $TOP compile_order.txt --cocotb=test_skmap_module $@ --pythonpath=$SCRIPT_DIR -g SKMAP_ID="ABCDEFGH" -g SKMAP_VERSION=1 -g SKMAP_CHECKSUM=0 -g SKMAP_VER_MAJOR=5 -g SKMAP_VER_MINOR=6 -g BASE_ADDR=0 -g RAMFACE_ADDR_W=8 -g RAMFACE_DATA_W=32 -g REGS_VAR_LEN=8
