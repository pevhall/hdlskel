// tb_main.cpp
// Simulation main for tb_skmap_tree_top: replica of the cocotb test of the
// vhdl testbench (fw/tb/vhdl/skmap/tb_py_skmap_tree/test_skmap_tree.py), run
// through the c++ skmap driver (sw/lib/cpp/skmap) instead of the python one.
//
// The class SimRegio adapts the ramface bus of the verilator model to
// hdlskel::regio::Regio (the driver's bus abstraction), so the test below
// talks to the simulated hardware exactly like the python test talks to nvc:
//
//   * make_module at address 0              (the python make_module)
//   * make_tree / read_all_tree / prints    (the python make_tree,
//     print_reg_map_cached, print_tree_cached)
//   * walk the kids chain to the first width leaf and trigger its
//     trigger_flags register                       (trigger_flags_write_trigger)
//   * read the tree and collect the raised flags   (check_assert_tree_cached)
//   * clear them and check again                   (clear_assert_tree)
//   * write the regio cache file and reload it     (read_cache_tree_write_to_file)

#include <verilated.h>
#include "Vtb_skmap_tree_top.h"

#include "hdlskel/regio/regio.hpp"
#include "hdlskel/regio/cache.hpp"
#include "hdlskel/skmap/log.hpp"
#include "hdlskel/skmap/module.hpp"
// Including the generated module registers it with the ModuleFactory
#include "hdlskel/skmap/autogen_test/test_skmap_tree_module.hpp"

#include <iostream>
#include <memory>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

using hdlskel::skmap::Module;
using hdlskel::skmap::RegOrFlag;
using hdlskel::skmap::Ass;
using hdlskel::skmap::autogen::TestSkmapTreeModule;

// keep the autogen translation unit (static ModuleFactory registration)
static bool module_registered = TestSkmapTreeModule::registered;

// the geometry of the design: these constants have to match the TREE_DEPTH /
// TREE_WIDTH parameters of tb_skmap_tree_top.sv (the defaults, run.sh does not
// override them). The checks below compare the tree the driver discovered with
// them, so changing one without the other fails the test instead of silently
// checking nothing.
static constexpr uint32_t TREE_DEPTH = 16;
static constexpr uint32_t TREE_WIDTH = 15;
static constexpr uint32_t SKMAP_ADDR_DEPTH_SEP = 0x1000;
static constexpr uint32_t SKMAP_ADDR_WIDTH_SEP = 0x100;

static double timestamp = 0;  // time in ps
double sc_time_stamp() { return timestamp; }

// ----------------------------------------------------------------------------
// the simulation + bus
// ----------------------------------------------------------------------------

struct BusError : public std::runtime_error {
  BusError(const std::string & m) : std::runtime_error(m) { }
};

struct Sim {
  Vtb_skmap_tree_top* top;
  int clk = 0;
  int unsigned bus_cycles = 0;

  explicit Sim(Vtb_skmap_tree_top* top_) : top(top_) { }

  void half_cycle() {
    clk = !clk;
    top->clk_i = clk;
    top->eval();
    timestamp += 500;  // ps, 1 ns period (like the cocotb Clock of the vhdl tb)
  }
  void cycle() { half_cycle(); half_cycle(); ++bus_cycles; }

  void rqst_idle() {
    // the register face is always enabled (the ramface_ce_i the vhdl cocotb
    // test sets to 1 before the first clock edge)
    top->ramface_ce_i      = 1;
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
// the test (replica of test_skmap_tree.py)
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

int main(int argc, char** argv, char** envp) {
  Verilated::commandArgs(argc, argv);
  auto* top = new Vtb_skmap_tree_top;

  // the elaboration checks of the design (the replica of the vhdl
  // architecture asserts) live in final blocks, final because Vivado
  // synthesis ignores initial. Running final() once here as well executes
  // them before the first clock edge, the way nvc reports an elaboration
  // assert of the vhdl run; the checks are pure, so the final() before the
  // delete below simply runs them a second time.
  top->final();
  Sim sim(top);

  // a few warm up cycles (the vhdl simulation starts the clock before the
  // cocotb test issues its first access)
  sim.rqst_idle();
  for (int ii = 0; ii < 4; ii++) sim.cycle();

  hdlskel::skmap::set_log_verbosity(hdlskel::skmap::LogVerbosity::info);

  try {
    auto regio = std::make_shared<SimRegio>(&sim);

    // --- the python: module = await skmap.make_module(ramface_ctrl, 0) ---
    auto module = Module::make_module(regio, 0, /*allow_unkowen=*/false);
    auto root = std::dynamic_pointer_cast<TestSkmapTreeModule>(module);
    check(root != nullptr, "module at address 0 is a TestSkmapTreeModule");
    if (root == nullptr) throw std::runtime_error("unexpected module type");

    // --- the python: await module.make_tree() ---
    module->make_tree();

    // --- the python module_depth walk: kids[0] chain down to the first
    // width leaf (the loop of the vhdl test) ---
    std::vector<std::shared_ptr<TestSkmapTreeModule>> module_depth;
    {
      auto current = root;
      while (true) {
        module_depth.push_back(current);
        auto kids = current->kids_with_class_cached<TestSkmapTreeModule>();
        if (kids.empty()) break;
        current = kids[0];
      }
    }
    check(module_depth.size() == TREE_DEPTH,
          "kids[0] chain has TREE_DEPTH = " + std::to_string(TREE_DEPTH) + " modules, got " + std::to_string(module_depth.size()));
    if (module_depth.size() < 2) throw std::runtime_error("module tree too shallow");

    // the branch (second to last of the chain) holds the width modules
    auto branch = module_depth[module_depth.size()-2];
    auto leaves = branch->kids_with_class_cached<TestSkmapTreeModule>();
    check(leaves.size() == TREE_WIDTH,
          "the branch module has TREE_WIDTH = " + std::to_string(TREE_WIDTH) + " kids, got " + std::to_string(leaves.size()));

    // --- the addresses the tree was built with (the vhdl SKMAP_ADDR_DEPTH /
    // SKMAP_ADDR_WIDTH constants, reported by the module heads) ---
    for (size_t ii = 0; ii < module_depth.size()-2; ii++) {
      uint32_t expect = static_cast<uint32_t>(ii+1)*SKMAP_ADDR_DEPTH_SEP;
      check(module_depth[ii]->len_kids() == 1,
            "depth module " + std::to_string(ii) + " has a single kid");
      check(module_depth[ii]->kid_addr_at(0) == expect,
            "depth module " + std::to_string(ii) + " kid address is " + hdlskel::skmap::str_addr(expect));
    }
    for (size_t ii = 0; ii < leaves.size(); ii++) {
      uint32_t expect = (TREE_DEPTH-1)*SKMAP_ADDR_DEPTH_SEP + static_cast<uint32_t>(ii)*SKMAP_ADDR_WIDTH_SEP;
      check(branch->kid_addr_at(ii) == expect,
            "branch kid " + std::to_string(ii) + " address is " + hdlskel::skmap::str_addr(expect));
    }

    // --- the k registers report the instantiation (the TREE_DEPTH /
    // TREE_WIDTH generics of the vhdl top) ---
    auto leaf = leaves[0];   // the python `m = module_depth[-1]`
    check(leaf->TREE_DEPTH() == TREE_DEPTH-1, "leaf k TREE_DEPTH == TREE_DEPTH-1");
    check(leaf->TREE_WIDTH() == 0,            "leaf k TREE_WIDTH == 0 (the first kid of the branch)");
    check(leaves[TREE_WIDTH-1]->TREE_WIDTH() == TREE_WIDTH-1, "last leaf k TREE_WIDTH == TREE_WIDTH-1");

    // --- the python: await m.trigger_flags_write_trigger((1<<width)-1) ---
    leaf->trigger_flags_write_trigger((1u << 5)-1);

    // --- the python: await module_top.read_all_tree(skip_self=True) then
    // check_assert_tree_cached (the rc read of read_all_tree reports the
    // raised flags and clears them in the hardware) ---
    module->read_all_tree(/*read_external_mem_cache=*/false, /*skip_self=*/true);
    check(leaf->trigger_flags_read_cached() == (1u << 5)-1, "the trigger_flags wt register reads back the written value");
    std::vector<RegOrFlag> list_reg;
    Ass ass = module->check_assert_tree_cached(Ass::debug, &list_reg);
    hdlskel::skmap::print_table_reg_list(list_reg, "Triggered Asserts");
    check(list_reg.size() == 5, "the trigger raised the 5 flags of the leaf, got " + std::to_string(list_reg.size()));
    check(ass >= Ass::fatal, "the raised flags report at least their assert level");

    // --- the python: await module_top.clear_assert_tree() and check again ---
    module->clear_assert_tree();
    module->read_all_tree(/*read_external_mem_cache=*/false, /*skip_self=*/false);
    list_reg.clear();
    module->check_assert_tree_cached(Ass::debug, &list_reg);
    check(list_reg.empty(), "after clear_assert_tree no flag is raised, got " + std::to_string(list_reg.size()));

    // --- the python print_reg_map_cached / print_tree_cached ---
    module->print_reg_map();
    module->print_tree_cached();

    // --- the python read_cache_tree_write_to_file + RegioCache reload ---
    const std::string cache_path = "skmap_tree_cache." + std::string(hdlskel::regio::CACHE_FILE_EXTENSION);
    module->read_cache_tree_write_to_file(cache_path);
    hdlskel::regio::RegioCache r_cache;
    r_cache.load_from_file(cache_path);
    check(!r_cache.regions().empty(), "the regio cache file reloaded with " + std::to_string(r_cache.regions().size()) + " regions");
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
