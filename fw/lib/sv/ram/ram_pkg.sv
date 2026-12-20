// ram_pkg.sv
// The ram_style_e enumeration of the memory primitives of the xpm wrappers
// (sksv_ram_2port_simple, sksv_fifo_fwft). The AUTO value is resolved by the
// selection functions of sksv_ram_2port_simple_ipkg (fw/lib/sv/ram).
//
// Like sksv_basic_pkg this package does not import itself into the compilation
// unit scope; the modules using it carry the import in their header.

`default_nettype none

package ram_pkg;

  typedef enum int {
    AUTO        = 0,
    DISTRIBUTED = 1,
    BLOCK       = 2,
    ULTRA       = 3,
    MIXED       = 4
  } ram_style_e;

  function automatic string to_str(input ram_style_e ram_style);
    if (ram_style == AUTO)        return "AUTO";
    if (ram_style == DISTRIBUTED) return "DISTRIBUTED";
    if (ram_style == BLOCK)       return "BLOCK";
    if (ram_style == ULTRA)       return "ULTRA";
    if (ram_style == MIXED)       return "MIXED";
    return "ILLEGAL";
  endfunction

endpackage

`default_nettype wire
