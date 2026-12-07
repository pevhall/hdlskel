--------------------------------------------------------------------------------
-- test bench internal package
--------------------------------------------------------------------------------
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.skhd_basic_pkg.all;

package tb_axi4_ramface_ctrler_ipkg is

  -- deterministic memory content, used by the ramface slave model and by the
  -- reference model of the test bench
  function mem_init_byte(b_idx : natural) return std_ulogic_vector;

end package;

package body tb_axi4_ramface_ctrler_ipkg is

  function mem_init_byte(b_idx : natural) return std_ulogic_vector is
  begin
    return to_slv(((b_idx*13)+5) mod 256, 8);
  end function;

end package body;

--------------------------------------------------------------------------------
-- ramface slave model used as the memory behind skhd_axi4_ramface_ctrler
--
-- A read reply is presented exactly LATENCY enabled clock cycles after the
-- cycle in which the request was presented.
--------------------------------------------------------------------------------
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.skhd_basic_pkg.all;
use work.skhd_vec_pkg.all;
use work.skhd_ramface_pkg.all;

use work.tb_axi4_ramface_ctrler_ipkg.all;

entity tb_ramface_slave_model is
  generic (
    ADDR_W  : natural;
    DATA_W  : natural;
    DEPTH   : natural;
    LATENCY : natural
  );
  port (
    clk_i : in  std_ulogic;
    ce_i  : in  std_ulogic := '1';

    rqst_i : in  ramface_rqst_t(
      addr(ADDR_W-1 downto 0),
      wren(DATA_W/8-1 downto 0),
      data(DATA_W-1 downto 0)
    );
    rply_o : out ramface_rply_t(
      data(DATA_W-1 downto 0)
    )
  );
end entity;

architecture sim of tb_ramface_slave_model is

  constant WREN_W : natural := DATA_W/8;
  constant WORD_W : natural := DATA_W/WREN_W;

  type mem_t is array (0 to DEPTH-1) of std_ulogic_vector(DATA_W-1 downto 0);

  function get_init_mem return mem_t is
    variable mem_v : mem_t;
  begin
    for idx in 0 to DEPTH-1 loop
      for wrd in 0 to WREN_W-1 loop
        mem_v(idx)(WORD_W*wrd+WORD_W-1 downto WORD_W*wrd) := mem_init_byte(idx*WREN_W + wrd);
      end loop;
    end loop;
    return mem_v;
  end function;

  signal z_rply : ramface_rply_t(data(DATA_W-1 downto 0)) := (
    en   => '0',
    fail => '0',
    data => (others => '0')
  );

begin

  assert LATENCY >= 1
    report "tb_ramface_slave_model only supports LATENCY >= 1"
    severity FAILURE;

  process(clk_i)
    variable mem_v     : mem_t := get_init_mem;
    variable rd_v      : std_ulogic_vector(0 to LATENCY-1) := (others => '0');
    variable rd_addr_v : vec_slv_t(0 to LATENCY-1)(ADDR_W-1 downto 0) := (others => (others => '0'));
    variable addr_v    : natural;
    variable rd_now_v  : std_ulogic;
  begin
    if rising_edge(clk_i) then
      if ce_i = '1' then

        addr_v   := to_integer(rqst_i.addr) mod DEPTH;
        rd_now_v := rqst_i.en and not (or rqst_i.wren);

        ------------------------------------------------------------
        -- a write is done in the cycle of the request
        ------------------------------------------------------------
        if rqst_i.en = '1' and (or rqst_i.wren) = '1' then
          for wrd in 0 to WREN_W-1 loop
            if rqst_i.wren(wrd) = '1' then
              mem_v(addr_v)(WORD_W*wrd+WORD_W-1 downto WORD_W*wrd) :=
                from_flat_vec(rqst_i.data, wrd, WORD_W);
            end if;
          end loop;
        end if;

        ------------------------------------------------------------
        -- the read reply comes back LATENCY cycles after the request
        ------------------------------------------------------------
        for k in LATENCY-1 downto 1 loop
          rd_v(k)      := rd_v(k-1);
          rd_addr_v(k) := rd_addr_v(k-1);
        end loop;
        rd_v(0)      := rd_now_v;
        rd_addr_v(0) := to_slv(addr_v, ADDR_W);

        z_rply.en   <= '0';
        z_rply.fail <= '0';
        if rd_v(LATENCY-1) = '1' then
          z_rply.en   <= '1';
          z_rply.data <= mem_v(to_integer(unsigned(rd_addr_v(LATENCY-1))) mod DEPTH);
        end if;

      end if;
    end if;
  end process;

  rply_o <= z_rply;

end architecture;
