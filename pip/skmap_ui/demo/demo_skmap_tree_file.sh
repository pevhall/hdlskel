#!/usr/bin/env bash
# Smoke test: build the module tree from the tree.skmap cache file and
# run the TUI against it.
#
#   bash demo_skmap_tree_file.sh            # interactive TUI
#   bash demo_skmap_tree_file.sh --smoke    # headless smoke test (exits 0)
#   SKMAP_UI_ARGS="--smoke" bash demo_skmap_tree_file.sh   # the same, CI style
#
# tree.skmap and test_skmap_tree_module.py are symlinks (in this demo/
# directory): tree.skmap is the tracked regio image captured from the tree
# test bench (test/data/test_tree.skmap, re-capture it with
# test/data/generate_test_skmap_files.sh), test_skmap_tree_module.py is the
# module driver generated for the same recipe.  Nothing has to be simulated
# to run this demo; the module .py must be imported (-I) so its class is
# registered before make_module() runs.
set -euo pipefail
cd "$(dirname "$0")"
# find the skmap_ui package next to this directory, no install needed
export PYTHONPATH="$(cd ../src && pwd)${PYTHONPATH:+:$PYTHONPATH}"
SKMAP_UI_ARGS="${SKMAP_UI_ARGS:-}"
exec python3 -m skmap_ui --load-cache-file tree.skmap -I test_skmap_tree_module.py $SKMAP_UI_ARGS "$@"
