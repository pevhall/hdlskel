// tb_main.cpp
// Simulation main for tb_ramface_regs: drives clk_i with a 1 ns period,
// the testbench itself stops the simulation ($finish) after its cycle limit
// (replica of the `--stop-time` of the nvc run.sh).

#include <verilated.h>
#include "Vtb_ramface_regs.h"

double timestamp = 0;  // time in ps

double sc_time_stamp() { return timestamp; }

int main(int argc, char** argv, char** envp) {
  Verilated::commandArgs(argc, argv);
  Vtb_ramface_regs* top = new Vtb_ramface_regs;

  // the elaboration checks of the design (the replica of the vhdl
  // architecture asserts) live in final blocks, final because Vivado
  // synthesis ignores initial. Running final() once here as well executes
  // them before the first clock edge, the way nvc reports an elaboration
  // assert of the vhdl run; the checks are pure, so the final() before the
  // delete below simply runs them a second time.
  top->final();

  int clk = 0;
  // reset phase: 3 clock cycles with rst_n_i = 0
  for (int i = 0; i < 3; i++) {
    for (int h = 0; h < 2; h++) {
      clk = !clk;
      top->clk_i = clk;
      top->rst_n_i = 0;
      top->eval();
      timestamp += 500;  // ps
    }
  }
  top->rst_n_i = 1;
  // half period = 500 ps, one eval per half period, run until the
  // testbench raises $finish (gotFinish)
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
