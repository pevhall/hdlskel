// tb_main.cpp
// Simulation main for tb_ram_2port_simple: drives clk_i with a 1 ns period
// and rst_n_i low for the first 8 cycles (the rd_data_rst_i of the testbench
// follows it, the read data path of the rams leaves the reset with it). The
// testbench itself stops the simulation ($finish) at its cycle limit.

#include <verilated.h>
#include "Vtb_ram_2port_simple.h"

double timestamp = 0;  // time in ps

double sc_time_stamp() { return timestamp; }

int main(int argc, char** argv, char** envp) {
  Verilated::commandArgs(argc, argv);
  Vtb_ram_2port_simple* top = new Vtb_ram_2port_simple;

  // the elaboration checks of the design live in final blocks (final because
  // Vivado synthesis ignores initial); running final() once here executes
  // them before the first clock edge, a missconfigured instance stops the
  // run at once.
  top->final();

  int clk = 0;
  // reset phase: 8 clock cycles with rst_n_i = 0
  for (int i = 0; i < 8; i++) {
    for (int h = 0; h < 2; h++) {
      clk = !clk;
      top->clk_i = clk;
      top->rst_n_i = 0;
      top->eval();
      timestamp += 500;  // ps
    }
  }
  top->rst_n_i = 1;
  // one eval per half period, run until the testbench raises $finish
  while (!Verilated::gotFinish()) {
    clk = !clk;
    top->clk_i = clk;
    top->eval();
    timestamp += 500;  // ps
  }

  top->final();
  delete top;
  return 0;
}
