// tb_main.cpp
// Simulation main for tb_fifo_fwft: drives clk_i with a 1 ns period and
// rst_n_i low for the first 8 cycles (the xpm fifo requires a reset of a few
// clock cycles, then the wr_rst_busy of the xpm runs some extra cycles, the
// testbench waits for src_rdy_o). The testbench itself stops the simulation
// ($finish) at its cycle limit.

#include <verilated.h>
#include "Vtb_fifo_fwft.h"

double timestamp = 0;  // time in ps

double sc_time_stamp() { return timestamp; }

int main(int argc, char** argv, char** envp) {
  Verilated::commandArgs(argc, argv);
  Vtb_fifo_fwft* top = new Vtb_fifo_fwft;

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
