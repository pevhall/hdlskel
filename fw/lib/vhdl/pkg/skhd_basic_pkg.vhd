library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

package skhd_basic_pkg is

  subtype uint8_t  is integer range 0     to 2**8-1;
  subtype sint8_t  is integer range 2**7  to 2**7-1;
  subtype uint16_t is integer range 0     to 2**16-1;
  subtype sint16_t is integer range 2**15 to 2**15-1;

  function zeros(w : natural) return std_ulogic_vector;
  function resize(v : std_ulogic_vector; W : natural) return std_ulogic_vector;

  constant NULL_INTEGER_VECTOR : integer_vector(0 to -1);
  constant NULL_BOOLEAN_VECTOR : boolean_vector(0 to -1);
  -- constant NULL_SLV : std_logic_vector(-1 downto 0);

  --
  function if_then_else(b : boolean; num1 : integer; num2 : integer) return integer;

  -- conversions
  function to_int(b : boolean) return integer;
  function to_sl(b : boolean) return std_ulogic;
  function to_sl(l : std_ulogic_vector) return std_ulogic;
  function to_bool(l : std_ulogic) return boolean;
  function to_slv(l : std_ulogic) return std_ulogic_vector;
  function to_slv(num : integer; w : natural) return std_ulogic_vector;
  function to_slv(str : string) return std_ulogic_vector;
  function to_vec_bool(l : std_ulogic_vector) return boolean_vector;

  function to_uint8 (v : sint8_t)  return uint8_t;
  function to_uint16(v : sint16_t) return uint16_t;
  function to_sint8 (v : uint8_t)  return sint8_t;
  function to_sint16(v : uint16_t) return sint16_t;

  function pad_to_signed( val : unsigned) return signed;
  function wrap_to_uns( val : signed) return unsigned;
  --
  function promote_to_sw_w(w : natural) return natural;

  --range conversion
  function rng_dt(lv : std_ulogic_vector) return std_ulogic_vector;
  -- maths
  function ceil_div(num : natural; div : natural) return natural;
  function ceil_multiple(num : integer; multiple : integer) return integer;
  function ceil_log_base(num : natural; base : natural) return natural;
  function ceil_log2(num : natural) return natural;
  function ceil_power_of_2(num : natural) return natural;
  function is_power_of_2(num: integer) return boolean;
  function ceil_root(num : natural; root : natural) return natural;
  procedure inc(num_io : inout integer; inc_i : in integer := 1);
  procedure inc(num_io : inout unsigned; inc_i : in integer := 1);

  -- flat_vec
  function from_flat_vec(flat : std_ulogic_vector; idx : natural; elem_w : natural) return std_ulogic_vector;
  procedure to_flat_vec(flat_io : inout std_ulogic_vector; idx_i : in natural; elem_i : in std_ulogic_vector);
end package;

package body skhd_basic_pkg is

  constant NULL_INTEGER_VECTOR : integer_vector(0 to -1) := (others => 0);
  constant NULL_BOOLEAN_VECTOR : boolean_vector(0 to -1) := (others => FALSE);
  -- constant NULL_SLV : std_logic_vector(-1 downto 0) := (others => '0');

  function zeros(w : natural) return std_ulogic_vector is
    constant SLV : std_ulogic_vector(w-1 downto 0) := (others => '0');
  begin
    return SLV;
  end function;

  function resize(v : std_ulogic_vector; W : natural) return std_ulogic_vector is
    variable result : std_ulogic_vector(W-1 downto 0);
  begin
    result(v'length-1 downto 0) := v;
    return result;
  end function;

  function if_then_else(b : boolean; num1 : integer; num2 : integer) return integer is
  begin
    if b then
      return num1;
    end if;
    return num2;
  end function;

  function to_int(b : boolean) return integer is
  begin
    if b then
      return 1;
    end if;
    return 0;
  end function;

  function to_sl(b : boolean) return std_ulogic is
  begin
    if b then
      return '1';
    end if;
    return '0';
  end function;

  function to_sl(l : std_ulogic_vector) return std_ulogic is
  begin
    assert l'length = 1
    severity FAILURE;
    return l(l'low);
  end function;

  function to_bool(l : std_ulogic) return boolean is
  begin
    if l = '1' then
      return TRUE;
    end if;
    return FALSE;
  end function;

  function to_slv(l : std_ulogic) return std_ulogic_vector is
    variable slv : std_ulogic_vector(0 downto 0) := (0 => l);
  begin
    return slv;
  end function;

  function to_slv(num : integer; w : natural) return std_ulogic_vector is
  begin
    if num < 0 then
      return std_ulogic_vector(to_signed(num, w));
    else
      return std_ulogic_vector(to_unsigned(num, w));
    end if;
  end function;

  function to_slv(str : string) return std_ulogic_vector is
    variable lv : std_ulogic_vector(str'length*8-1 downto 0);
    variable char_lv : std_ulogic_vector(7 downto 0);
    variable lv_idx : natural := 0;
  begin
    for ii in str'range loop
      char_lv := to_slv(character'pos(str(ii)),8);
      to_flat_vec(lv, lv_idx, char_lv);
      inc(lv_idx);
    end loop;
    return lv;
  end function;

  function to_vec_bool(l : std_ulogic_vector) return boolean_vector is
    variable v : boolean_vector(0 to l'length-1);
  begin
    for ii in v'range loop
      v(ii) := to_bool(l(ii));
    end loop;
    return v;
  end function;

  function to_uint8 (v : sint8_t)  return uint8_t is
  begin
    return if_then_else( v < 0, v + 2**8, v);
  end function;

  function to_uint16(v : sint16_t) return uint16_t is
  begin
    return if_then_else( v < 0, v + 2**16, v);
  end function;

  function to_sint8 (v : uint8_t)  return sint8_t is
  begin
    return if_then_else( v >= 2**7, v - 2**8, v);
  end function;

  function to_sint16(v : uint16_t) return sint16_t is
  begin
    return if_then_else( v >= 2**15, v - 2**16, v);
  end function;

  function pad_to_signed( val : unsigned) return signed is
    variable sval : signed( val'high+1 downto val'low);
  begin
    sval := signed('0' & val);
    return sval;
  end function;

  function wrap_to_uns( val : signed) return unsigned is
    variable uval : unsigned( val'high-1 downto val'low);
  begin
    uval := unsigned( val ( uval'range ));
    return uval;
  end function;

  function promote_to_sw_w(w : natural) return natural is
  begin
    return 2**ceil_log2(ceil_multiple(w, 8));
  end function;

  function rng_dt(lv : std_ulogic_vector) return std_ulogic_vector is
    variable lv_dt : std_ulogic_vector(lv'length-1 downto 0) := lv;
  begin
    return lv_dt;
  end function;

  function ceil_div(num : natural; div : natural) return natural is
  begin
    return (num + div-1) / div;
  end function;

  function ceil_multiple(num : integer; multiple : integer) return integer is
  begin
    return ceil_div(num, multiple)*multiple;
  end function;
  
  function ceil_log_base(num : natural; base : natural) return natural is
    variable power   : natural := 1;
    variable result : natural := 0;
  begin
    assert base > 1 severity FAILURE;
    -- Increase result until base**result >= num
    while power < num loop
      power := power * base;
      inc(result);
    end loop;

    -- while temp > base - 1 loop
    --   result := result + 1;
    --   temp   := ceil_div(temp, base);
    -- end loop;

    return result;
  end function;

  function ceil_power_of_2(num : natural) return natural is
  begin
    return 2**ceil_log2(num);
  end function;

  function ceil_log2(num : natural) return natural is
  begin
    return ceil_log_base(num, 2);
  end function;

  function is_power_of_2(num: integer) return boolean is
  begin
    return ceil_power_of_2(num) = num;
  end function;

  function ceil_root(num : natural; root : natural) return natural is
    variable lo     : natural := 1;
    variable hi     : natural := num;
    variable mid    : natural;
    variable power  : natural;
    variable result : natural;
  begin
    if root = 0 then
      return 0;
    end if;

    if num <= 1 then
      return num;
    end if;

    while lo < hi loop
      mid := lo + (hi - lo) / 2;

      power := 1;

      for i in 0 to root-1 loop
        power := power * mid;
        if power >= num then
          exit;
        end if;
      end loop;

      if power >= num then
        hi := mid;
      else
        lo := mid + 1;
      end if;
    end loop;
    result := lo;
    return result;
  end function;

  procedure inc(num_io : inout integer; inc_i : in integer := 1) is
  begin
    num_io := num_io + inc_i;
  end procedure;

  procedure inc(num_io : inout unsigned; inc_i : in integer := 1) is
  begin
    num_io := num_io + inc_i;
  end procedure;

  function from_flat_vec(flat : std_ulogic_vector; idx : natural; elem_w : natural) return std_ulogic_vector is
  begin
    return flat(elem_w*(idx+1)-1 downto elem_w*idx);
  end function;

  procedure to_flat_vec(flat_io : inout std_ulogic_vector; idx_i : in natural; elem_i : in std_ulogic_vector) is
    constant L : natural := elem_i'length;
  begin
    flat_io(L*(idx_i+1)-1 downto L*idx_i) := elem_i;
  end procedure;

end package body;
