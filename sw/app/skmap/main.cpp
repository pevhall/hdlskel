#include "hdlskel/skmap/log.hpp"
#include "hdlskel/skmap/module.hpp"
#include "hdlskel/regio/tcp/regio_cli_utils.hpp"
#include "hdlskel/regio/tcp/regio_tcp.hpp"
// Including the generated modules registers them with the ModuleFactory
#include "hdlskel/skmap/autogen_test/recipe_test_bench_module.hpp"
#include "hdlskel/skmap/autogen_test/test_skmap_tree_module.hpp"

#include <CLI/CLI.hpp>

#include <iostream>
#include <memory>
#include <string>
#include <vector>

using hdlskel::skmap::Module;
using hdlskel::skmap::RegOrFlag;
using hdlskel::skmap::Ass;

// Reference the generated modules' `registered` statics so the linker keeps
// the autogen library (as-needed), which registers the modules with the
// ModuleFactory in their static initialisers.
static bool modules_registered =
    hdlskel::skmap::autogen::RecipeTestBenchModule::registered &&
    hdlskel::skmap::autogen::TestSkmapTreeModule::registered;

// Mirrors parse_args in pip/skmap/src/skmap/cli_utils.py
int skmap_main(int argc, char** argv);

int main(int argc, char** argv) {
    try {
        return skmap_main(argc, argv);
    } catch (const std::exception& e) {
        // e.g. an unknown module id, a bad cache file or an unmapped address.
        std::cerr << "Error: " << e.what() << "\n";
        return 1;
    }
}

int skmap_main(int argc, char** argv) {
    CLI::App app{
        "Interact with skmap regio server or cached skmap files",
        "Skmap Utility"
    };

    // --- regio.cli_utils.add_parser_args (-i, --load-cache-file, -p, --mtu, --debug-print-regio) ---
    hdlskel::regio::cli::RegioArgs regio_args;
    hdlskel::regio::cli::add_parser_args(app, regio_args);

    hdlskel::skmap::addr_t addr = 0;
    app.add_option("-a,--addr", addr, "Regio Address")
        ->capture_default_str()
        ->transform([](std::string s) { return std::to_string(hdlskel::regio::cli::auto_int(s)); });

    bool map = false;
    bool tree = false;
    bool asserts = false;
    bool allow_unkowen = false;
    bool clear = false;
    app.add_flag("-m,--map", map, "Print SKMap reg map");
    app.add_flag("-t,--tree", tree, "Traverse tree");
    app.add_flag("-s,--asserts", asserts, "print asserts");
    // The canonical spelling is --allow-unknown (like the python skmap cli
    // in pip/skmap/src/skmap/cli_utils.py), the old misspelled options stay
    // accepted.
    app.add_flag("-x,--allow-unknown,--allow-unkowen,--allow-unknowen", allow_unkowen,
                 "allow unknown modules (returns a default unknown module)");
    app.add_flag("-c,--clear", clear, "Clear all `read clear` registers");

    // The python skmap cli (`pip/skmap/src/skmap/cli_utils.py`) calls this
    // option --read-into-regio-cache-file, it reads the modules *into* the file.
    // Its opposite, --write-from-regio-cache-file, has no c++ version yet: the
    // c++ RegioCache can only be read and saved, it cannot write a module back.
    std::string read_into_regio_cache_file;
    app.add_option("--read-into-regio-cache-file", read_into_regio_cache_file,
                   "If specified, read the modules into this regio cache file");

    // -v, -vv, -vvv
    int verbose = 0;
    app.add_flag("-v", verbose, "Increase logging verbosity (repeat up to -vv)");

    CLI11_PARSE(app, argc, argv);

    // Mirrors setup_logger(verbose) in pip/skmap/src/skmap/cli_utils.py:
    // default shows errors and warnings, -v adds info, -vv adds debug.
    hdlskel::skmap::set_log_verbosity(
        verbose >= 2 ? hdlskel::skmap::LogVerbosity::debug
      : verbose == 1 ? hdlskel::skmap::LogVerbosity::info
                     : hdlskel::skmap::LogVerbosity::error);

    auto regio = hdlskel::regio::cli::make_regio_from_args(regio_args);

    // --- Mirrors main in pip/skmap/src/skmap/cli_utils.py ---
    auto module = Module::make_module(regio, addr, allow_unkowen);
    // the cache file option works on every module of the tree, so the tree is
    // read and made even without -t (as in the python cli)
    bool read_tree = tree || !read_into_regio_cache_file.empty();
    if (read_tree) {
        module->read_all_tree(/*read_external_mem_cache=*/false, /*skip_self=*/true);
    }

    if (read_tree) {
        module->make_tree();
    }

    if (tree) {
        module->print_tree_cached();
    }

    if (map) {
        module->print_reg_map();
    }

    if (asserts) {
        Ass log_ass = Ass::debug;
        std::vector<RegOrFlag> list_reg;
        Ass ass = tree
            ? module->check_assert_tree_cached(log_ass, &list_reg)
            : module->check_assert_cached(log_ass, &list_reg);
        hdlskel::skmap::print_table_reg_list(list_reg, "Asserts (max " + hdlskel::skmap::str(ass) + ")");
    }

    if (clear) {
        if (tree) {
            std::cout << "Clearing all RC regs in tree\n";
            module->clear_reg_rc_tree();
        } else {
            std::cout << "Clearing all RC regs in module\n";
            module->clear_reg_rc();
        }
    }

    if (!read_into_regio_cache_file.empty()) {
        module->read_cache_tree_write_to_file(read_into_regio_cache_file);
    }

    return 0;
}
