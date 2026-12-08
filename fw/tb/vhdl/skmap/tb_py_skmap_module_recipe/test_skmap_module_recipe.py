import sys
import ast
import asyncio
import cocotb
import tbskel.ramface
import regio.tcp_server_single
import skmap
import skmap.basic
import logging
from pathlib import Path

from dataclasses import dataclass

from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

from recipe_test_bench_module import RecipeTestBenchModule


MEM_RW_OFFSET = 0x1_0000;
MEM_RO_OFFSET = 0x2_0000;

def assert_all_ones(vec):
    assert vec.value == (1<<len(vec))-1

def loopback_ram(rqst, rply, data_offset,  mem : list[int], check : list[bool], cntrs = None, ro = False):
    rply.fail.value = 0
    if rqst.en.value == 0:
        rply.en.value = 0
        rply.data.value = 0
    else:
        a = int(rqst.addr.value)
        if ro:
            rd = True
        else:
            rd = rqst.wren.value == 0
        wr = not rd
        rply.en.value = rd
        expected_data = a + data_offset
        if rd:

            # print(f'mem[{a}] -> {mem[a]}')
            rply.data.value = mem[a]
        else:
            rply.data.value = 0
        if wr:
            assert_all_ones(rqst.wren)
            mem[a] = rqst.data.value
            # print(f'mem[{a}] <- {mem[a]}')
            if check[0]:
                assert rqst.data.value == expected_data
        if cntrs is not None:
            if rd:
                cntrs.rd += 1
            if wr:
                cntrs.wr += 1


async def reg_loopback(dut, rw_cntrs, ro_cntrs, check:list[bool]):
    rw_mem = [0] * 2**len(dut.mem_rw_rqst_o.addr)
    ro_mem = [0] * 2**len(dut.mem_ro_rqst_o.addr)
    for ii in range(len(ro_mem)):
        ro_mem [ii] = MEM_RO_OFFSET + ii
    while True:
        await RisingEdge(dut.clk_i)
        if dut.regs_wt_trigger_o.value != 0:
            wt = int(dut.regs_wt_o.value)
            dut.debug_flag0_i.value = (wt>>0)&1
            dut.info_flag1_i.value  = (wt>>1)&1
            dut.warn_flag2_i.value  = (wt>>2)&1
            dut.error_flag3_i.value = (wt>>3)&1
            dut.fatal_flag4_i.value = (wt>>4)&1
            await RisingEdge(dut.clk_i)
            dut.debug_flag0_i.value = 0
            dut.info_flag1_i.value  = 0
            dut.warn_flag2_i.value  = 0
            dut.error_flag3_i.value = 0
            dut.fatal_flag4_i.value = 0

        loopback_ram(dut.mem_rw_rqst_o, dut.mem_rw_rply_i, MEM_RW_OFFSET, cntrs=rw_cntrs, mem=rw_mem, check=check);
        loopback_ram(dut.mem_ro_rqst_o, dut.mem_ro_rply_i, MEM_RO_OFFSET, ro = True, cntrs=ro_cntrs, mem=ro_mem, check=check);


@cocotb.test()
async def test_skmap_module_test_acc_types(dut):
    logging.basicConfig(level=logging.DEBUG,stream=sys.stderr,force=True)
    run_server = cocotb.plusargs.get("run_server")
    assert isinstance(run_server, str)
    run_server = ast.literal_eval(run_server)
    print(f"{run_server=}")

    dut.ramface_ce_i.value = 1

    dut.bit_bool_rc_i.value = 0
    dut.bit_ro_i.value = 0


    for ii in range(dut.RO_LEN.value):
        dut.regs_ro_i[ii].value = ii
    for ii in range(dut.RW_LEN.value):
        dut.regs_rc_i[ii].value = 0
    dut.reg_s_rc_i.value = 0
    dut.debug_flag0_i.value = 0
    dut.info_flag1_i.value = 0
    dut.warn_flag2_i.value = 0
    dut.error_flag3_i.value = 0
    dut.fatal_flag4_i.value = 0
    dut.debug_flag_vec_i.value = 1
    dut.mem_rw_ptr_i.value = 0

    dut.mem_rw_rply_i.en.value   = 0
    dut.mem_rw_rply_i.fail.value = 0
    dut.mem_rw_rply_i.data.value = 0

    dut.mem_ro_rply_i.en.value   = 0
    dut.mem_ro_rply_i.fail.value = 0
    dut.mem_ro_rply_i.data.value = 0



    @dataclass
    class RamCntrs:
        rd : int = 0
        wr : int = 0

    rw_cntrs = RamCntrs()
    ro_cntrs = RamCntrs()

    cocotb.start_soon(Clock(dut.clk_i, 1, unit="ns").start())
    check = [True]
    cocotb.start_soon(reg_loopback(dut, rw_cntrs, ro_cntrs, check))

    ramface_ctrl = tbskel.ramface.make_RamfaceCtrlBytes_default_ports(dut)
    print(f'{dut.RAMFACE_LATENCY.value=}')
    await RisingEdge(dut.clk_i)

    logging.basicConfig(level=logging.DEBUG)
    # await skmap.Module.read_init_module_data(ramface_ctrl, 0)
    module = await skmap.make_module(ramface_ctrl, 0) #type:ignore
    # module.print_reg_map_cached()
    assert isinstance(module, RecipeTestBenchModule)
    assert module.regs_wt_read_cached() == dut.REGS_WT_INIT.value
    # fw_init can take the value from the recipe itself, then the firmware
    # module has no *_INIT generic for it (see the recipe toml): bit_bool_wt
    # boots with the integer 1, bit_wt with the value of the ipkg INT_1
    assert module.bit_bool_wt_read_cached() == 1, "fw_init = 1"
    assert module.bit_wt_read_cached()      == 1, 'fw_init = "{INT_1}"'
    # and the mode that does use a generic still takes it (BIT_BOOL_RW_INIT='1')
    assert module.bit_bool_rw_read_cached() == True
    # a 32 bit value and a negative one travel through the firmware as a vhdl
    # integer, both only work the signed way of skmap_map_acc_k
    assert module.reg_u32_read_cached() == 1,  'fw_init = 1 in a 32 bit register'
    assert module.reg_s16_read_cached() == -5, 'fw_init = -5 in a signed register'
    # a signed k register with an equation width (t = "s{INT_11}"), the value
    # travels the signed map_acc way (the testbench generic is -100)
    assert module.TEST_S11 == -100
    # the derived constants of the recipe, a read-only property whose value
    # is computed from the (read) values of the constants it uses; the
    # firmware has the same values as its internal generics / parameters
    assert module.N_INT2       == -2
    assert module.MEM_RO_DEPTH == (int(dut.MEM_RO_WIDTH.value) + 7) // 8 * 2**int(dut.MEM_RO_ADDR_W.value)
    assert module.MAX_TEST     == max(module.MEM_RO_DEPTH, module.MEM_RW_LEN)
    assert module.FLOAT_TEST   == module.MAX_TEST / 1024
    print(f'{await module.regs_rw_read()=}')
    if 1:
        RW_LEN   = module.regs_rw_inst.value_type.vec_len 
        RW_VAL_W = module.regs_rw_inst.value_type.width 
        # RW_LEN = module.regs_rw_value_type.vec_len 
        # RW_VAL_W = module.regs_rw_value_type.width 
        assert RW_LEN is not None
        assert RW_VAL_W is not None
        # the recipe v_check of regs_rw accepts a value of the module user
        # between -2 and 100 (min and max of the register value are replaced by
        # it), the recipe v_convert_wr stores (10 - v * 10) in the register
        await module.regs_rw_write_idx(0, 100)
        await module.regs_rw_write_idx(1, -2)
        for ii in range(2,RW_LEN):
            await module.regs_rw_write_idx(ii,2*ii)

        # a value of the module user that does not pass the v_check is rejected
        try:
            await module.regs_rw_write_idx(0, 101)
            assert False, 'regs_rw_write_idx(0, 101) should have raised, 101 is over the v_check'
        except ValueError as e:
            print(f'expected v_check error: {e}')
        # a raw write gets the value of the register, the value of the module
        # user it represents is checked as well (the max of a signed
        # RW_VAL_W bit register is far over the check)
        try:
            await module.regs_rw_write_idx_raw(1, (1 << (RW_VAL_W - 1)) - 1)
            assert False, 'the maximum register value is far over the v_check'
        except ValueError as e:
            print(f'expected v_check error: {e}')
        # what is written is the value of the module user, the register holds
        # the converted value, reading it back gives the same value
        await module.regs_rw_write_idx(2, 4)
        assert await module.regs_rw_read_idx_raw(2) == 10 - (4 * 10)
        assert await module.regs_rw_read_idx(2) == 4

        # temp has a v_convert_wr, it works with a float, the raw register is s16
        await module.temp_write(-4.25)
        # the scale is the k register RO_VAL_W, raw = -4.25 * 12 = -51
        # assert await module.temp_read_raw() == -4.25 * module.RO_VAL_W
        assert await module.temp_read() == -4.25
        print(f'{await module.temp_read()=}, {await module.temp_read_raw()=}')
        # print(f'{module.regs_rw_read_cached()=}')
        # print(f'{await module.regs_rw_read()=}')
        # print(f'{await module.regs_ro_read()=}')
    await module.regs_wt_write_trigger(0x1F)

    # print(f'{await module.regs_rw_read()=}')
    await module.read_all()
    # print(f'{await module.regs_rw_read()=}')
    await module.ctrl_flag_0_write(True)
    module.print_reg_map_cached()
    # print('write zero')
    await module.write_zero_all_rc()
    # print('update')
    await module.read_all()
    module.print_reg_map_cached()

    list_reg = []
    _ = module.check_assert_tree_cached(skmap.Ass.debug, list_reg)
    skmap.print_table_reg_list(list_reg, title=f'Asserts')

    module.mem_rw_inst._regio.log_regio = False
    rw_data = [0] * (dut.MEM_RW_LEN.value)
    for ii in range(len(rw_data)):
        rw_data[ii] = ii + MEM_RW_OFFSET
    await module.mem_rw_write(0, skmap.basic.list_int_to_bytes(rw_data, 4))
    rw_data_bytes = await module.mem_rw_read(0, module.mem_rw_size)
    rw_data = skmap.basic.bytes_to_list_int(rw_data_bytes, 4)
    print(f'rw_data = {[hex(a) for a in rw_data]}\n')

    for ii, rw_v in enumerate(rw_data):
        assert ii + MEM_RW_OFFSET == rw_v

    await module.mem_rw_write(0, rw_data_bytes)

    ro_data = await module.mem_ro_read(0, module.mem_ro_size)
    ro_data = skmap.basic.bytes_to_list_int(ro_data, 4)
    print(f'ro_data = {[hex(a) for a in ro_data]}\n')

    for ii, ro_v in enumerate(ro_data):
        assert ii + MEM_RO_OFFSET == ro_v

    print(f'rw ops = (rd {rw_cntrs.rd}, wr {rw_cntrs.wr})')
    print(f'ro ops = (rd {ro_cntrs.rd}, wr {ro_cntrs.wr})')

    check[0] = False

    # await module.mem_ro_read(0, module.mem_ro_size)

    if 0:
        module.read_cache_tree_write_to_file(Path('module_recipe.skmap'))

    if run_server:
        server = regio.tcp_server_single.RegioTcpServer(ramface_ctrl) #type:ignore
        await server.start()

    for _ in range(100):
        await RisingEdge(dut.clk_i)


    # await Timer(50, unit="ns")  # wait a bit
    # await FallingEdge(dut.clk_i)  # wait for falling edge/"negedge"

    assert True

