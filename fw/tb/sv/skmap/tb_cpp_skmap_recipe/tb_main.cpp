// tb_main.cpp
// Simulation main for tb_recipe_top: replica of the cocotb test of the vhdl
// testbench (fw/tb/vhdl/skmap/tb_py_skmap_module_recipe/test_skmap_module_recipe.py),
// run through the c++ skmap driver (sw/lib/cpp/skmap) instead of the python one.
//
// The class SimRegio adapts the ramface bus of the verilator model to
// hdlskel::regio::Regio (the driver's bus abstraction), so the test below
// talks to the simulated hardware exactly like the python test talks to nvc:
//
//   * the design inputs of the test (regs_ro_i = 0..RO_LEN-1, the flags,
//     debug_flag_vec_i = 1, ...) are driven before the clock starts,
//   * the loopback rams of the python reg_loopback are the MemLoop members:
//     the rw memory stores the written word (checked against address +
//     MEM_RW_OFFSET while check_mem is on), the ro memory answers
//     address + MEM_RO_OFFSET, both count their operations,
//   * the regs_wt_trigger_o replay: the five lanes of regs_wt_o drive
//     debug_flag0_i ... fatal_flag4_i for one cycle after a wt trigger,
//   * the python asserts became the check() calls of the test body.

#include <verilated.h>
#include "Vtb_recipe_top.h"

#include "hdlskel/regio/regio.hpp"
#include "hdlskel/skmap/log.hpp"
#include "hdlskel/skmap/module.hpp"
// Including the generated module registers it with the ModuleFactory
#include "hdlskel/skmap/autogen_test/recipe_test_bench_module.hpp"

#include <algorithm>
#include <cmath>
#include <functional>
#include <iostream>
#include <memory>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

using hdlskel::skmap::Module;
using hdlskel::skmap::RegOrFlag;
using hdlskel::skmap::Ass;
using hdlskel::skmap::autogen::RecipeTestBenchModule;

// keep the autogen translation unit (static ModuleFactory registration)
static bool module_registered = RecipeTestBenchModule::registered;

// the geometry of the design: these constants have to match the parameters of
// tb_recipe_top.sv / the -G options of run.sh (the values of the vhdl run.py
// generics). The checks below compare the map the driver discovered with them,
// so changing one without the other fails the test instead of silently
// checking nothing.
static constexpr uint32_t RO_LEN         = 3;
static constexpr uint32_t RO_VAL_W       = 12;
static constexpr uint32_t RW_LEN         = 3;
static constexpr uint32_t RW_VAL_W       = 12;
static constexpr uint32_t MEM_RW_LEN     = 32;  // 32 bit words
static constexpr uint32_t MEM_RO_WORDS   = 8;   // 2 ** MEM_RO_ADDR_W, 32 bit words
static constexpr uint32_t REGS_WT_INIT   = 15;
// the data offsets of the loopback memories (the python MEM_RW_OFFSET /
// MEM_RO_OFFSET: the ram answers a read with <address> + offset, a write has
// to write exactly that)
static constexpr uint32_t MEM_RW_OFFSET  = 0x1'0000;
static constexpr uint32_t MEM_RO_OFFSET  = 0x2'0000;

static double timestamp = 0;  // time in ps
double sc_time_stamp() { return timestamp; }

// ----------------------------------------------------------------------------
// the simulation + bus
// ----------------------------------------------------------------------------

struct BusError : public std::runtime_error {
  BusError(const std::string & m) : std::runtime_error(m) { }
};

// a loopback ram of the python loopback_ram: combinational reply driven from
// the request at the clock edge (the python coroutine runs on RisingEdge and
// drives rply from the rqst of that edge), operation counters and the pattern
// check of the python `check` flag
struct MemLoop {
  std::vector<uint32_t> mem;
  uint32_t data_offset;
  bool ro = false;
  uint32_t rd = 0;
  uint32_t wr = 0;
  int errors = 0;

  MemLoop(size_t words, uint32_t offset, bool ro_)
    : mem(words, 0), data_offset(offset), ro(ro_) { }
};

struct Sim {
  Vtb_recipe_top* top;
  int clk = 0;
  int unsigned bus_cycles = 0;
  bool check_mem = true;   // the python check[0] flag
  bool wt_clear_next = false;  // the flags of the last wt trigger go away one cycle later
  MemLoop mem_rw {MEM_RW_LEN, MEM_RW_OFFSET, false};
  MemLoop mem_ro {MEM_RO_WORDS, MEM_RO_OFFSET, true};

  explicit Sim(Vtb_recipe_top* top_) : top(top_) {
    // the python test preloads the ro memory: ro_mem[ii] = MEM_RO_OFFSET + ii
    for (uint32_t ii = 0; ii < MEM_RO_WORDS; ii++) mem_ro.mem[ii] = MEM_RO_OFFSET + ii;
  }

  void half_cycle() {
    clk = !clk;
    top->clk_i = clk;
    top->eval();
    timestamp += 500;  // ps, 1 ns period (like the cocotb Clock of the vhdl tb)
    if (clk) rising_edge();
  }
  void cycle() { half_cycle(); half_cycle(); ++bus_cycles; }

  // everything the python reg_loopback does on RisingEdge
  void rising_edge() {
    // the wt trigger replays regs_wt_o on the five design flags for one cycle
    if (top->regs_wt_trigger_o) {
      top->debug_flag0_i = (top->regs_wt_o >> 0) & 1;
      top->info_flag1_i  = (top->regs_wt_o >> 1) & 1;
      top->warn_flag2_i  = (top->regs_wt_o >> 2) & 1;
      top->error_flag3_i = (top->regs_wt_o >> 3) & 1;
      top->fatal_flag4_i = (top->regs_wt_o >> 4) & 1;
      wt_clear_next = true;
    }
    else if (wt_clear_next) {
      top->debug_flag0_i = 0;
      top->info_flag1_i  = 0;
      top->warn_flag2_i  = 0;
      top->error_flag3_i = 0;
      top->fatal_flag4_i = 0;
      wt_clear_next = false;
    }
    loop_mem(top->mem_rw_rqst_vld_o,  top->mem_rw_rqst_addr_o,  top->mem_rw_rqst_wren_o,  top->mem_rw_rqst_data_o,
             mem_rw,
             top->mem_rw_rply_vld_i,  top->mem_rw_rply_error_i, top->mem_rw_rply_data_i);
    // the ro face has no wren / data (rqst_ro_t), every request is a read
    if (top->mem_ro_rqst_vld_o) {
      uint32_t a = top->mem_ro_rqst_addr_o;
      top->mem_ro_rply_vld_i   = 1;
      top->mem_ro_rply_error_i = 0;
      top->mem_ro_rply_data_i  = mem_ro.mem[a];
      mem_ro.rd++;
      if (check_mem && (mem_ro.mem[a] != a + MEM_RO_OFFSET)) {
        errors();
      }
    }
    else {
      top->mem_ro_rply_vld_i   = 0;
      top->mem_ro_rply_error_i = 0;
      top->mem_ro_rply_data_i  = 0;
    }
  }

  static void errors() { throw BusError("loopback memory pattern check failed"); }

  template <class VLD, class ERR, class DATA>
  void loop_mem(uint32_t vld, uint32_t addr, uint32_t wren, uint32_t data,
                MemLoop & m, VLD & rply_vld, ERR & rply_error, DATA & rply_data) {
    rply_error = 0;
    if (!vld) {
      rply_vld = 0;
      rply_data = 0;
      return;
    }
    const bool rd = (wren == 0);
    rply_vld = rd ? 1 : 0;
    rply_data = rd ? m.mem[addr] : 0;
    if (rd) {
      m.rd++;
    }
    else {
      if (wren != 0xF) throw BusError("loopback ram: a write does not enable every byte lane");
      m.wr++;
      if (check_mem && (data != addr + m.data_offset)) {
        errors();
      }
      m.mem[addr] = data;
    }
  }

  void rqst_idle() {
    // the register face is always enabled (the ramface_ce_i the vhdl cocotb
    // test sets to 1 before the first clock edge)
    top->ramface_ce_i        = 1;
    top->ramface_rqst_vld_i  = 0;
    top->ramface_rqst_addr_i = 0;
    top->ramface_rqst_wren_i = 0;
    top->ramface_rqst_data_i = 0;
  }

  // idle cycles with no reply on the bus (flushes any in flight reply before
  // the next request, so a stale reply is never taken for the new one)
  void quiesce() {
    for (int idle = 0; idle < 8; ) {
      cycle();
      if (top->ramface_rply_vld_o) { idle = 0; }
      else { ++idle; }
    }
  }

  uint32_t rd_word(uint32_t addr_word) {
    top->ramface_rqst_vld_i  = 1;
    top->ramface_rqst_addr_i = addr_word;
    top->ramface_rqst_wren_i = 0;
    top->ramface_rqst_data_i = 0;
    cycle();
    rqst_idle();
    for (int ii = 0; ii < 256; ii++) {
      cycle();
      if (top->ramface_rply_vld_o) {
        if (top->ramface_rply_error_o) throw BusError("reply reported an error");
        uint32_t data = top->ramface_rply_data_o;
        quiesce();
        return data;
      }
    }
    throw BusError("read timeout (no reply for address " + std::to_string(addr_word) + ")");
  }

  void wr_word(uint32_t addr_word, uint32_t data, uint32_t wren) {
    top->ramface_rqst_vld_i  = 1;
    top->ramface_rqst_addr_i = addr_word;
    top->ramface_rqst_wren_i = wren;
    top->ramface_rqst_data_i = data;
    cycle();
    rqst_idle();
    quiesce();
  }

  // byte view of the word oriented bus (replica of the python
  // make_RamfaceCtrlBytes_default_ports: unaligned accesses read / write the
  // whole word that covers them)
  void read_bytes(size_t addr, std::span<std::byte> data) {
    if (data.empty()) return;
    size_t first_word = addr & ~static_cast<size_t>(3);
    for (size_t w = first_word; w < addr + data.size(); w += 4) {
      uint32_t word = rd_word(static_cast<uint32_t>(w / 4));
      for (int bb = 0; bb < 4; bb++) {
        size_t idx = w + bb;
        if ((idx >= addr) && (idx < addr + data.size())) {
          data[idx - addr] = static_cast<std::byte>((word >> (8*bb)) & 0xff);
        }
      }
    }
  }
  void write_bytes(size_t addr, std::span<const std::byte> data) {
    if (data.empty()) return;
    size_t first_word = addr & ~static_cast<size_t>(3);
    for (size_t w = first_word; w < addr + data.size(); w += 4) {
      uint32_t word = 0;
      uint32_t wren = 0;
      for (int bb = 0; bb < 4; bb++) {
        size_t idx = w + bb;
        if ((idx >= addr) && (idx < addr + data.size())) {
          word |= static_cast<uint32_t>(static_cast<uint8_t>(data[idx - addr])) << (8*bb);
          wren |= 1u << bb;
        }
      }
      wr_word(static_cast<uint32_t>(w / 4), word, wren);
    }
  }
};

// hdlskel::regio::Regio backend of the verilator model
class SimRegio : public hdlskel::regio::Regio {
public:
  explicit SimRegio(Sim * sim) : m_sim(sim) { }
protected:
  void dev_read (size_t addr, std::span<std::byte>       data) override { m_sim->read_bytes(addr, data); }
  void dev_write(size_t addr, std::span<const std::byte> data) override { m_sim->write_bytes(addr, data); }
private:
  Sim * m_sim;
};

// ----------------------------------------------------------------------------
// the test (replica of test_skmap_module_recipe.py)
// ----------------------------------------------------------------------------

static int errors = 0;
static int checks = 0;

static void check(bool ok, const std::string & what) {
  checks++;
  if (!ok) {
    errors++;
    std::cout << "Error: " << what << std::endl;
  } else {
    std::cout << "check: " << what << std::endl;
  }
}

// a helper for the two python `try: ... assert False` blocks: the call has to
// throw (the v_check of the recipe rejects the value)
static void check_rejects(const std::function<void()> & write, const std::string & what) {
  try {
    write();
    check(false, what + " was expected to be rejected, it went through");
  }
  catch (const std::exception & e) {
    std::cout << "expected check error: " << e.what() << std::endl;
    check(true, what + " is rejected by the v_check of the recipe");
  }
}

static std::vector<uint8_t> words_to_bytes(const std::vector<uint32_t> & words) {
  std::vector<uint8_t> bytes;
  for (uint32_t w : words) {
    bytes.push_back(static_cast<uint8_t>( w        & 0xff));
    bytes.push_back(static_cast<uint8_t>((w >>  8) & 0xff));
    bytes.push_back(static_cast<uint8_t>((w >> 16) & 0xff));
    bytes.push_back(static_cast<uint8_t>((w >> 24) & 0xff));
  }
  return bytes;
}

static std::vector<uint32_t> bytes_to_words(const std::vector<uint8_t> & bytes) {
  std::vector<uint32_t> words;
  for (size_t ii = 0; ii + 3 < bytes.size(); ii += 4) {
    words.push_back(static_cast<uint32_t>(bytes[ii])
                  | (static_cast<uint32_t>(bytes[ii+1]) <<  8)
                  | (static_cast<uint32_t>(bytes[ii+2]) << 16)
                  | (static_cast<uint32_t>(bytes[ii+3]) << 24));
  }
  return words;
}

int main(int argc, char** argv, char** envp) {
  Verilated::commandArgs(argc, argv);
  auto* top = new Vtb_recipe_top;

  // the elaboration checks of the design (the replica of the vhdl
  // architecture asserts) live in final blocks, final because Vivado
  // synthesis ignores initial. Running final() once here as well executes
  // them before the first clock edge, the way nvc reports an elaboration
  // assert of the vhdl run; the checks are pure, so the final() before the
  // delete below simply runs them a second time.
  top->final();
  Sim sim(top);

  // --- the design inputs, the values the python test applies before the
  // first clock edge ---
  top->bit_bool_rc_i = 0;
  top->bit_ro_i      = 0;
  uint32_t regs_ro = 0;
  for (uint32_t ii = 0; ii < RO_LEN; ii++) regs_ro |= (ii & ((1u<<RO_VAL_W)-1u)) << (RO_VAL_W*ii);
  top->regs_ro_i = regs_ro;             // regs_ro_i[ii] = ii
  top->regs_rc_i = 0;
  top->reg_s_rc_i = 0;
  top->debug_flag0_i = 0;
  top->info_flag1_i  = 0;
  top->warn_flag2_i  = 0;
  top->error_flag3_i = 0;
  top->fatal_flag4_i = 0;
  top->debug_flag_vec_i = 1;            // the python value 1 (lane 0 raised)
  top->mem_rw_ptr_i = 0;
  top->mem_rw_rply_vld_i = 0; top->mem_rw_rply_error_i = 0; top->mem_rw_rply_data_i = 0;
  top->mem_ro_rply_vld_i = 0; top->mem_ro_rply_error_i = 0; top->mem_ro_rply_data_i = 0;
  sim.rqst_idle();

  // a few warm up cycles (the vhdl simulation starts the clock before the
  // cocotb test issues its first access)
  for (int ii = 0; ii < 4; ii++) sim.cycle();

  hdlskel::skmap::set_log_verbosity(hdlskel::skmap::LogVerbosity::info);

  try {
    auto regio = std::make_shared<SimRegio>(&sim);

    // --- the python: module = await skmap.make_module(ramface_ctrl, 0) ---
    auto module = Module::make_module(regio, 0, /*allow_unkowen=*/false);
    auto m = std::dynamic_pointer_cast<RecipeTestBenchModule>(module);
    check(m != nullptr, "module at address 0 is a RecipeTestBenchModule");
    if (m == nullptr) throw std::runtime_error("unexpected module type");

    // --- the k registers report the parameters of the instantiation (the
    // -G values of run.sh, the generics of the vhdl run.py) ---
    check(m->RO_LEN()     == RO_LEN,     "k RO_LEN == 3");
    check(m->RO_VAL_W()   == RO_VAL_W,   "k RO_VAL_W == 12");
    check(m->RW_LEN()     == RW_LEN,     "k RW_LEN == 3");
    check(m->RW_VAL_W()   == RW_VAL_W,   "k RW_VAL_W == 12");
    check(m->MEM_RW_LEN() == MEM_RW_LEN, "k MEM_RW_LEN == 32");
    check(m->MEM_RO_ADDR_W() == 3,       "k MEM_RO_ADDR_W == 3");
    check(m->FLAGK1() == false,          "k flag FLAGK1 is 0");
    check(m->FLAGK2() == true,           "k flag FLAGK2 is 1");

    // --- the derived constants of the recipe, a read-only function whose
    // value is computed from the (read) values of the constants it uses
    // (the values match the -G options above: MEM_RO_WIDTH 32, ADDR_W 3) ---
    check(m->N_INT2() == -2,                            "derived N_INT2 == -2");
    check(m->MEM_RO_DEPTH() == 32 / 8 * (1 << 3),       "derived MEM_RO_DEPTH == 32");
    check(m->MAX_TEST() == std::max(m->MEM_RO_DEPTH(), (int)MEM_RW_LEN), "derived MAX_TEST == max(MEM_RO_DEPTH, MEM_RW_LEN)");
    check(m->FLOAT_TEST() == m->MAX_TEST() / 1024.0f,   "derived FLOAT_TEST == MAX_TEST / 1024");

    // --- the fw_init values of the recipe (python asserts) ---
    check(m->regs_wt_read_cached() == REGS_WT_INIT, "regs_wt boots with REGS_WT_INIT = 15");
    check(m->bit_bool_wt_read_cached() == 1,  "fw_init = 1");
    check(m->bit_wt_read_cached()      == 1,  "fw_init = \"{INT_1}\"");
    check(m->bit_bool_rw_read_cached() == true, "BIT_BOOL_RW_INIT generic = 1");
    check(m->reg_u32_read_cached()     == 1,  "fw_init = 1 in a 32 bit register");
    check(m->reg_s16_read_cached()     == -5, "fw_init = -5 in a signed register");

    // --- the ro register bank driven by the top (regs_ro_i[ii] = ii) ---
    {
      bool ok = true;
      for (uint32_t ii = 0; ii < RO_LEN; ii++) {
        if (m->regs_ro_read_idx_cached(ii) != static_cast<int64_t>(ii)) ok = false;
      }
      check(ok, "the regs_ro ro bank reads the values driven on regs_ro_i");
    }
    check(m->regs_rc_read_cached().size() == RW_LEN, "the regs_rc rc bank has RW_LEN lanes");
    check(m->reg_s_rc_read_cached() == 0, "reg_s_rc (width from the recipe expression cdiv(INT_33,5)) reads 0");

    // --- regs_rw: the recipe v_check / v_convert of the module user value ---
    // (a value between -2 and 100, the register holds 10 - v * 10)
    m->regs_rw_write_idx(0, 100);
    m->regs_rw_write_idx(1, -2);
    for (uint32_t ii = 2; ii < RW_LEN; ii++) m->regs_rw_write_idx(ii, 2*static_cast<int>(ii));
    check_rejects([&]{ m->regs_rw_write_idx(0, 101); },
                  "regs_rw_write_idx(0, 101), over the v_check");
    check_rejects([&]{ m->regs_rw_write_idx_raw(1, (1 << (RW_VAL_W-1)) - 1); },
                  "regs_rw_write_idx_raw(1, the maximum register value), far over the v_check");
    m->regs_rw_write_idx(2, 4);
    check(m->regs_rw_read_idx_raw(2) == 10 - (4*10), "the register holds the converted value (10 - v*10)");
    check(m->regs_rw_read_idx(2) == 4, "reading it back gives the value of the module user");

    // --- temp: a float with a v_convert, the raw register is s16 ---
    m->temp_write(-4.25);
    check(m->temp_read() == -4.25f, "temp reads back the float (-4.25 * RO_VAL_W = -51 raw)");
    check(m->temp_read_raw() == -51, "temp raw is -51");

    // --- the wt trigger: the five lanes raise debug_flag0 .. fatal_flag4 ---
    m->regs_wt_write_trigger(0x1F);
    m->read_all(false, false);
    check( m->debug_flag0_read_cached() && m->info_flag1_read_cached()
        && m->warn_flag2_read_cached()  && m->error_flag3_read_cached()
        && m->fatal_flag4_read_cached(),
        "the regs_wt trigger raised the five flags through the trigger replay");
    {
      std::vector<RegOrFlag> list_reg;
      m->check_assert_tree_cached(Ass::debug, &list_reg);
      hdlskel::skmap::print_table_reg_list(list_reg, "Raised Asserts");
      check(list_reg.size() >= 5, "the raised flags are reported by check_assert_tree_cached, got "
                                  + std::to_string(list_reg.size()));
    }

    // --- the python: ctrl_flag_0_write(True), write_zero_all_rc, read_all ---
    m->ctrl_flag_0_write(true);
    m->print_reg_map();
    m->write_zero_all_rc();
    m->read_all(false, false);
    m->print_reg_map();
    check(m->ctrl_flag_0_read_cached() == true,
          "the rw ctrl_flag_0 survives the write_zero_all_rc of the rc registers");
    check(m->debug_flag0_read_cached() == false,
          "the rc flags are read and cleared by the read_all after the trigger");

    // --- the external rw memory (python mem_rw_write / mem_rw_read) ---
    {
      std::vector<uint32_t> rw_data(MEM_RW_LEN);
      for (uint32_t ii = 0; ii < MEM_RW_LEN; ii++) rw_data[ii] = ii + MEM_RW_OFFSET;
      m->mem_rw_write(0, words_to_bytes(rw_data));
      check(sim.mem_rw.wr == MEM_RW_LEN, "the whole rw memory was written once, wr = "
                                         + std::to_string(sim.mem_rw.wr));
      auto rd_bytes = m->mem_rw_read(0, m->mem_rw_size());
      auto rd_words = bytes_to_words(rd_bytes);
      bool ok = (rd_words.size() == rw_data.size());
      for (size_t ii = 0; ok && (ii < rd_words.size()); ii++) ok = (rd_words[ii] == rw_data[ii]);
      check(ok, "the rw memory reads back the written pattern (loopback stores it)");
      // write it again (the loopback keeps checking the pattern while
      // check_mem is on, like the python check[0] until the end of the test)
      m->mem_rw_write(0, rd_bytes);
      check(sim.mem_rw.wr == 2*MEM_RW_LEN, "the rw memory was written twice, wr = "
                                           + std::to_string(sim.mem_rw.wr));
      check(sim.mem_rw.rd >= MEM_RW_LEN, "the rw memory was read word by word, rd = "
                                         + std::to_string(sim.mem_rw.rd));
    }

    // --- the external ro memory (answers <address> + MEM_RO_OFFSET) ---
    {
      auto ro_bytes = m->mem_ro_read(0, m->mem_ro_size());
      auto ro_words = bytes_to_words(ro_bytes);
      bool ok = (ro_words.size() == MEM_RO_WORDS);
      for (size_t ii = 0; ok && (ii < ro_words.size()); ii++) ok = (ro_words[ii] == MEM_RO_OFFSET + ii);
      check(ok, "the ro memory answers the pattern (address + 0x2_0000)");
      check(sim.mem_ro.rd == MEM_RO_WORDS, "the ro memory was read word by word, rd = "
                                           + std::to_string(sim.mem_ro.rd));
    }
    sim.check_mem = false;

    // --- the ro memory pointer register ---
    check(m->mem_rw_ptr_read_cached() == 0, "the mem_rw_ptr ro register reads the driven 0");

    // --- the tree print (the python print_reg_map_cached) ---
    m->print_reg_map();
  }
  catch (const std::exception & e) {
    errors++;
    std::cout << "Error: " << e.what() << std::endl;
  }

  std::cout << (errors == 0 ? "PASSED" : "FAILED") << " with " << checks
            << " checks, " << errors << " errors (" << sim.bus_cycles << " bus cycles)" << std::endl;

  top->final();
  delete top;
  return (errors == 0) ? 0 : 1;
}
