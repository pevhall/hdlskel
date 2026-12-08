// Test the recipe value options of the C++ library: `v_check` (value limit of
// the module user) and `v_convert_wr` / `v_convert_rd` (conversion between the
// user value and the value of the register). Runs on a captured regio file,
// no simulation needed:
//   sw/build/test/test_skmap_check test/data/test_recipe.skmap
#include "hdlskel/regio/cache.hpp"
#include "hdlskel/skmap/module.hpp"
#include "hdlskel/skmap/reg.hpp"
#include "hdlskel/skmap/autogen_test/recipe_test_bench_module.hpp"

#include <array>
#include <cmath>
#include <iostream>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

using namespace hdlskel::skmap;

// Qualified, this file has `using namespace hdlskel::skmap`, where the
// unqualified name is also the float_t of <math.h> (see basic_types.hpp).
using skmap_float_t = hdlskel::skmap::float_t;

static int g_checks = 0;
static int g_failed = 0;

#define CHECK(cond)                                                      \
    do {                                                                 \
        g_checks++;                                                      \
        if (!(cond)) {                                                   \
            g_failed++;                                                  \
            std::cerr << "FAILED " << __FILE__ << ":" << __LINE__ << ": " \
                      << #cond << "\n";                                  \
        }                                                                \
    } while (0)

#define CHECK_THROWS(expr)                                               \
    do {                                                                 \
        g_checks++;                                                      \
        bool threw = false;                                              \
        try { (void)(expr); } catch (const std::exception &) { threw = true; } \
        if (!threw) {                                                    \
            g_failed++;                                                  \
            std::cerr << "FAILED " << __FILE__ << ":" << __LINE__        \
                      << ": expected an exception from " << #expr << "\n"; \
        }                                                                \
    } while (0)

// The checks of this test are all fatal, a failing one fails the test
#define ASSERT(cond) CHECK(cond)

static std::shared_ptr<autogen::RecipeTestBenchModule> make_module(const std::string & file) {
    auto regio = std::make_shared<hdlskel::regio::RegioCache>();
    regio->load_from_file(file);
    // the registered module with the id of the recipe is created by the factory
    auto module = Module::make_module(regio, 0);
    return std::dynamic_pointer_cast<autogen::RecipeTestBenchModule>(module);
}

// The recipe checks that RW_MULT (printed as its value 2) divides the value.
static const std::string RW_LEN_CHECK = "((v % 2) == 0)";
// regs_rw: v_type 'f' and v_check "{ (v >= N_INT2) && (v <= 100) }", N_INT2 is
// a derived constant ({-1*INT_2}), printed as its value -2, with the recipe
// v_convert_wr "{10-v*10}" (raw = 10 - user * 10)
static const std::string REGS_RW_CHECK = "((v >= -2) && (v <= 100))";

static void test_v_check_scalar(autogen::RecipeTestBenchModule & m) {
    // RW_LEN is a constant register (a k reg) of the recipe with a v_check,
    // the firmware value is 3, so the check has to fail and be printed
    ASSERT(m.RW_LEN_inst()->v_check().has_value());
    ASSERT(m.RW_LEN_inst()->v_check()->str == RW_LEN_CHECK);
    CHECK(m.RW_LEN_inst()->has_limit());
    // v_type of a uint register, it is what the recipe v_type defaults to
    CHECK(m.RW_LEN_inst()->v_type() == VType::u);
    CHECK(m.RW_LEN() == 3);
    CHECK(m.RW_LEN_inst()->ass_check_cached(Ass::none, nullptr) == Ass::error);
    ASSERT(m.RW_LEN_inst()->str_value_cached() == RW_LEN_CHECK + " 3");
    // the check text resolves names, the recipe is not needed to print a module
    ASSERT(m.RW_LEN_inst()->str_value_cached().find("RW_MULT") == std::string::npos);

    // RW_MULT() is 2, an even value passes
    const auto check = m.RW_LEN_inst()->v_check();
    CHECK((*check)(4));
    CHECK(!(*check)(5));
}

static void test_v_check_vec(autogen::RecipeTestBenchModule & m) {
    // regs_rw: a [3]s12 vector with v_type 'f', the v_check is on the value of
    // the module user, the recipe v_convert_wr "{10-v*10}" gives
    // raw = 10 - user * 10, so a raw of 30 is the user value -2 and -990 is 100
    auto regs = m.regs_rw_inst();
    CHECK(regs->v_check().has_value());
    CHECK(regs->v_check()->str == REGS_RW_CHECK);
    CHECK(regs->v_type() == VType::f);

    // the *_raw functions take the register value, the check still applies, to
    // the user value the register value represents
    regs->write_vec_sint_cached({10, 30, -990});
    CHECK_THROWS(regs->write_vec_sint_cached({10, 30, 40}));      // user -3, below -2
    CHECK_THROWS(regs->write_vec_sint_cached({10, 30, -1000}));   // user 101, above 100
    CHECK_THROWS(regs->write_idx_sint_cached(0, 40));
    regs->write_idx_sint_cached(0, 5);
    CHECK(regs->read_idx_sint_cached(0) == 5);

    // the functions of the module user convert, the whole vector with
    // read_vec_converted / write_vec_converted and one element per index. A
    // *_cached write only touches the cache, so it is read back with *_cached.
    m.regs_rw_write_cached({0.5, -2.0, 100.0});
    CHECK(m.regs_rw_read_cached_raw() == (std::vector<sint_t>{5, 30, -990}));
    const std::vector<skmap_float_t> user = m.regs_rw_read_cached();
    ASSERT(user.size() == 3);
    CHECK(user[0] == 0.5);
    CHECK(user[1] == -2.0);
    CHECK(user[2] == 100.0);
    CHECK(m.regs_rw_read_idx_cached(1) == -2.0);
    m.regs_rw_write_idx_cached(2, 1.5);
    CHECK(m.regs_rw_read_idx_cached(2) == 1.5);
    CHECK(regs->read_idx_sint_cached(2) == -5);        // raw = 10 - 1.5 * 10
    // the v_check is on the value of the module user, the converted functions
    // check it before they convert
    CHECK_THROWS(m.regs_rw_write_cached({0.5, -2.0, 101.0}));
    CHECK_THROWS(m.regs_rw_write_idx_cached(0, 101.0));

    // the round trip of the non cached functions, the regio sees the converted
    // values of the register, the read gives the user values back
    m.regs_rw_write({0.5, 1.0, 2.0});
    CHECK(m.regs_rw_read_raw() == (std::vector<sint_t>{5, 0, -10}));
    CHECK(m.regs_rw_read() == (std::vector<skmap_float_t>{0.5, 1.0, 2.0}));

    // the printed values are the values of the module user, not the values of
    // the register
    m.regs_rw_write_cached({2.5, 0.0, -1.0});
    CHECK(regs->ass_check_cached(Ass::none, nullptr) == Ass::none);
    auto s = regs->str_value_cached();
    ASSERT(s == REGS_RW_CHECK + " [ 2.5, 0, -1 ]");

    // a firmware can write a value that does not pass the check (the raw bytes
    // bypass it), reading it back asserts, the check is printed with it
    const std::array<std::byte, 2> raw_bad = {static_cast<std::byte>(0x0A), static_cast<std::byte>(0x0B)}; // s12 -1270 (0xB0A), user value 128
    regs->write_idx_bytes_cached(0, raw_bad);
    CHECK(regs->ass_check_cached(Ass::none, nullptr) == Ass::error);
    ASSERT(regs->str_value_cached() == REGS_RW_CHECK + " [ 128, 0, -1 ]");
    // leave a value that passes, the other tests look at this module too
    m.regs_rw_write_idx_cached(0, 2.5);
}

static void test_v_convert_scalar(autogen::RecipeTestBenchModule & m) {
    // temp: v_type 'f', v_convert_wr "{ v * RO_VAL_W }", the scale is a k
    // register, its value comes from the firmware (12 in this cached image),
    // the v_check uses a float number and the float built-in $ceil of the k
    // register MEM_RW_LEN (32 in this image, $ceil(10.1*32) = 324)
    const sint_t scale = m.RO_VAL_W();
    ASSERT(scale == 12);
    ASSERT(m.MEM_RW_LEN() == 32);
    // printing resolves the k parameters of the expressions to their numbers,
    // only `v` stays (the v_check is printed with the value of MEM_RW_LEN)
    const std::string temp_check = "((v >= -1000.0) && (v <= $ceil((10.1 * 32))))";
    auto temp = m.temp_inst();
    CHECK(temp->has_v_convert());
    CHECK(temp->v_type() == VType::f);
    // the stored texts keep the k names (a k register has its value only at
    // runtime), they are resolved when printed, see resolve_expr_names
    ASSERT(temp->v_convert()->str == "(v * RO_VAL_W)");
    ASSERT(temp->v_convert()->str_inv == "(v / RO_VAL_W)");
    ASSERT(temp->v_check()->str == "((v >= -1000.0) && (v <= $ceil((10.1 * MEM_RW_LEN))))");
    ASSERT(temp->resolve_expr_names("(v * RO_VAL_W)") == "(v * 12)");

    // the default functions are the user domain (float_t), the *_raw ones the
    // register domain
    m.temp_write(1.5);
    CHECK(m.temp_read_raw() == 1.5*scale);
    CHECK(m.temp_read_cached() == 1.5);
    m.temp_write_cached_raw(-scale);
    CHECK(m.temp_read_cached() == -1.0);

    // the rounding is the python one, half away from zero (raw 1.5 -> 2)
    // a *_cached write only writes the cache, so it is read back with a *_cached read
    m.temp_write_cached(1.5/scale);
    CHECK(m.temp_read_cached_raw() == 2);
    m.temp_write_cached(-1.5/scale);
    CHECK(m.temp_read_cached_raw() == -2);

    // the user value is v_check'ed before it is converted (the bound is
    // $ceil(10.1*MEM_RW_LEN) = 324, far below the s16 overflow of the converted
    // value, so a user value that does not fit the register is not reachable
    // here)
    CHECK_THROWS(m.temp_write(2000.0));

    // a raw write gets the value of the register, its user value is checked too
    CHECK_THROWS(m.temp_write_raw(20000));  // 20000/12 is above the check

    // the raw bytes are what a firmware can write, they bypass the check, the
    // read has to assert
    const std::array<std::byte, 2> raw_1250 = {static_cast<std::byte>(0x98), static_cast<std::byte>(0x3A)}; // 15000 = 1250*scale
    temp->write_bytes_cached(raw_1250);
    CHECK(m.temp_read_cached() == 1250.0);
    CHECK(temp->ass_check_cached(Ass::none, nullptr) == Ass::error);
    auto s = temp->str_value_cached();
    ASSERT(s == temp_check + " 1250");

    m.temp_write(12.25);
    CHECK(m.temp_read_raw() == 147);       // 12.25*12
    ASSERT(temp->str_value_cached() == temp_check + " 12.25");
    CHECK(temp->ass_check_cached(Ass::none, nullptr) == Ass::none);

    // whole words only, RW_LEN is the suffix of MEM_RW_LEN and stays
    ASSERT(temp->resolve_expr_names("(v % MEM_RW_LEN)") == "(v % 32)");
    ASSERT(temp->resolve_expr_names("(v % RW_LENX)") == "(v % RW_LENX)");
    ASSERT(temp->resolve_expr_names("(v)") == "(v)");
}

// the value conversion works with float_t, the type of a recipe `v_type = "f"`,
// so a generated module does not have to change when the float width changes.
// Qualified, see the skmap_float_t alias above (the float_t of <math.h>).
static_assert(std::is_same_v<decltype(std::declval<autogen::RecipeTestBenchModule &>().temp_read_cached()), skmap_float_t>);
static_assert(std::is_same_v<decltype(std::declval<autogen::RecipeTestBenchModule &>().temp_read()), skmap_float_t>);
// a converted vector gives the float value of every element (a vector that
// asked Reg::read_converted for it would not even compile, the code generator
// has to use the RegVec read_vec_converted / write_vec_converted)
static_assert(std::is_same_v<decltype(std::declval<autogen::RecipeTestBenchModule &>().regs_rw_read_cached()),
                             std::vector<skmap_float_t>>);
static_assert(std::is_same_v<decltype(std::declval<autogen::RecipeTestBenchModule &>().regs_rw_read_idx_cached(0)),
                             skmap_float_t>);

static void test_recipe_values(autogen::RecipeTestBenchModule & m) {
    // A few plain values of the recipe, to be sure the regio layout did not move
    CHECK(m.RO_LEN() == 3);
    CHECK(m.RW_LEN() == 3);
    CHECK(m.RW_MULT() == 2);
    // the recipe float built-ins, mirrors of recipe_functions.py (round is
    // half away from zero like std::round, not the banker's python round)
    CHECK(recipe_functions::round(2.5)   == 3);
    CHECK(recipe_functions::round(-2.5)  == -3);
    CHECK(recipe_functions::round(10.4)  == 10);
    CHECK(recipe_functions::ceil(10.1)   == 11);
    CHECK(recipe_functions::ceil(-10.1)  == -10);
    CHECK(recipe_functions::ceil(3.0)    == 3);
    CHECK(recipe_functions::floor(10.9)  == 10);
    CHECK(recipe_functions::floor(-10.1) == -11);
    CHECK(recipe_functions::floor(3.0)   == 3);
    CHECK(recipe_functions::to_float(3)  == 3.0);
    CHECK(m.ctrl_flag_0_read_cached() == true);
    CHECK(m.ctrl_flag_8_read_cached() == false);

    // a wt register is triggered with *_write_trigger (a regio write), the
    // *_write_cached functions only touch the cache of the module
    m.regs_wt_write_cached(0x15);
    CHECK(m.regs_wt_read_cached() == 0x15);
    m.bit_bool_wt_write_cached(true);
    CHECK(m.bit_bool_wt_read_cached() == true);

    m.regs_rw_write_cached({2, 4, 6});
    auto vec = m.regs_rw_read_cached();
    ASSERT(vec.size() == 3);
    CHECK(vec[0] == 2);
    CHECK(vec[1] == 4);
    CHECK(vec[2] == 6);
    // the vector without a value conversion keeps its int interface
    m.regs_rw_write_idx_cached(1, 8);
    CHECK(m.regs_rw_read_idx_cached(1) == 8);
    CHECK(m.regs_rw_read_idx_cached(0) == 2);
}

int main(int argc, char ** argv) {
    if (argc != 2) {
        std::cerr << "usage: " << argv[0] << " <regio cache file>\n";
        return 2;
    }
    auto module = make_module(argv[1]);
    ASSERT(module != nullptr);
    CHECK(module->name() == "recipe_test_bench_module");

    test_v_check_scalar(*module);
    test_v_check_vec(*module);
    test_v_convert_scalar(*module);
    test_recipe_values(*module);

    if (g_failed != 0) {
        std::cerr << g_failed << " of " << g_checks << " checks FAILED\n";
        return 1;
    }
    std::cout << g_checks << " checks passed\n";
    return 0;
}
