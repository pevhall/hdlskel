// tb_main.cpp
// Simulation main for tb_delay_variable: clk_i a 1 us period, the reset the
// classical harness of the repository (the replica of tb_ram_2port_simple):
// 8 full periods with rst_n_i = 0 (the first eval clk 0 rst 0 NO edge; the
// evals ABOVE the edge: the posedges 1..8 with the reset ACTIVE the window,
// the negedges of the window run no model), the release ABOVE the negedge 8,
// then one eval per half period until the testbench raises $finish.

#include <verilated.h>
#include "Vtb_delay_variable.h"

double timestamp = 0;  // time in ps (the half period 500 ps, the period 1 us)

double sc_time_stamp() { return timestamp; }

int main(int argc, char** argv, char** envp) {
  Verilated::commandArgs(argc, argv);
  Vtb_delay_variable* top = new Vtb_delay_variable;

  // the elaboration checks of the design live in final blocks: run final()
  // once before the first clock edge, a missconfigured instance stops the
  // run at once.
  top->final();

  int clk = 0;
  // the reset phase: 8 clock cycles with rst_n_i = 0 (the posedges 1..8 run
  // with the reset ACTIVE, the window of the reset the module resets in)
  for (int i = 0; i < 8; i++) {
    for (int h = 0; h < 2; h++) {
      clk = !clk;
      top->clk_i = clk;
      top->rst_n_i = 0;
      top->eval();
      timestamp += 500;  // ps
    }
  }
  top->rst_n_i = 1;  // the release ABOVE the negedge 8 (the classical
                     // harness of the repository, the window 8 posedges)

  // one eval per half period (the eval ABOVE the edge: the eval clk 1 the
  // posedge, the eval clk 0 the negedge which runs the model of the
  // testbench ABOVE the next posedge)
  for (int half = 0; !Verilated::gotFinish() && half < 20000; half++) {
    clk = !clk;
    top->clk_i = clk;
    top->eval();
    timestamp += 500;  // ps
  }

  top->final();
  delete top;
  return 0;
}
