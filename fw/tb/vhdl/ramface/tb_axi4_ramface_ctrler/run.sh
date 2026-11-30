#!/usr/bin/env sh

# the globs of hdldepends.toml are resolved relative to that file, a relative --top-file
# relative to the working directory, so run from the testbench directory
cd "$(dirname "$0")" || exit 1

hdldepends hdldepends.toml --top-file ./tb_axi4_ramface_ctrler.vhd -o compile-order-paths ./compile_order.txt
hdlworkflow --work=hdlskel nvc tb_axi4_ramface_ctrler compile_order.txt --gui --wave gtkwave --stop-time 30 us
