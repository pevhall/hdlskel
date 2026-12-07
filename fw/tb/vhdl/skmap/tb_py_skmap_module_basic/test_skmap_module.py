import cocotb
import tbskel.ramface
import skmap

from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

# This test bench simulates the `skhd_skmap_module` entity of the library directly
# (run.sh names it as the top), with generics picked on the command line and no
# recipe behind it. Nothing is known about its registers, so the module is built
# with `allow_unknowen`: `skmap` returns its own `ModuleUnkowen`, which takes the
# number of registers from the head of the design and models every register as
# raw bits of one regio word. What is checked here is that the head the design
# writes back is a head skmap can parse, and that the register map prints.

async def reg_loopback(dut):
    # the test bench is the memory of the register face: whatever is written is
    # read back (the design has no register storage of its own)
    while True:
        await RisingEdge(dut.clk_i)
        for ii in range(len(dut.regs_var_wr_data_o)):
            dut.regs_var_rd_data_i[ii].value = dut.regs_var_wr_data_o[ii].value


@cocotb.test()
async def test_skmap_module(dut):

    dut.ramface_ce_i.value = 1
    cocotb.start_soon(Clock(dut.clk_i, 1, unit="ns").start())
    cocotb.start_soon(reg_loopback(dut))

    ramface_ctrl = tbskel.ramface.make_RamfaceCtrlBytes_default_ports(dut)
    await RisingEdge(dut.clk_i)

    module = await skmap.make_module(ramface_ctrl, 0, allow_unknowen = True)
    module.print_reg_map_cached()

    # the head of the design has to report the register count of the generics
    # (run.sh asks for REGS_VAR_LEN=8, a variable register is one regio word)
    assert module.size_var == 8*4, f'{module.size_var=}'

    for _ in range(5):
        await RisingEdge(dut.clk_i)
