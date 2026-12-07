--------------------------------------------------------------------------------
-- skhd_axi4_ramface_ctrler test bench
--
-- Drives the AXI4 slave interface with incrementing burst traffic and checks
-- every read data beat, the write responses, the burst strobe behaviour and the
-- ramface reply timing against a byte level reference model.
--------------------------------------------------------------------------------
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use ieee.math_real.all;

use work.skhd_basic_pkg.all;
use work.skhd_vec_pkg.all;
use work.skhd_ramface_pkg.all;
use work.skhd_axi4_pkg.all;

use work.tb_axi4_ramface_ctrler_ipkg.all;

entity tb_axi4_ramface_ctrler is
  generic (
    ADDR_W          : natural := 12;   -- byte address space of the axi4 slave
    DATA_W          : natural := 32;
    RAMFACE_LATENCY : natural := 3;
    CE_STALL_PCT    : natural := 0; --40;  -- percentage of the clock cycles where ramface_ce_i = '0'
    STALL_PCT       : natural := 30;  -- percentage of the random AXI stalls
    CLK_PERIOD      : time := 10 ns
  );
end entity;

architecture sim of tb_axi4_ramface_ctrler is

  constant BYTE_W     : natural := DATA_W/8;
  constant WORD_SHIFT : natural := ceil_log2(BYTE_W);
  constant MEM_WORDS  : natural := 2**(ADDR_W-WORD_SHIFT);  -- what the AXI byte address can reach
  constant MEM_BYTES  : natural := MEM_WORDS*BYTE_W;
  constant STALL_P    : real := real(STALL_PCT)/100.0;

  -- the number of clock cycles a stall free read burst is allowed to take on top
  -- of the number of beats (address issue, ramface latency and reply buffering)
  constant PERF_SLACK : natural := 8;    -- cycles of setup/drain that are allowed on top of a burst

  -- the stimulus is sampled and driven this far before the clock edge, so that the test bench
  -- and the dut look at exactly the same signal values (the dut updates its outputs with the
  -- clock edge, the test bench changes its stimulus right after the clock edge)
  constant T_SETUP : time := 1 ns;

  signal clk     : std_ulogic := '0';
  signal ce      : std_ulogic := '1';
  signal sim_end : boolean := FALSE;

  signal m2s : axi4_m2s_t(
    aw(addr(ADDR_W-1 downto 0)),
    w(strb(BYTE_W-1 downto 0),
      data(DATA_W-1 downto 0)),
    ar(addr(ADDR_W-1 downto 0))
  ) := (
    aw     => (valid => '0', addr => (others => '0'), len => (others => '0'), size => (others => '0')),
    w      => (valid => '0', last => '0', strb => (others => '0'), data => (others => '0')),
    bready => '0',
    ar     => (valid => '0', addr => (others => '0'), len => (others => '0'), size => (others => '0')),
    rready => '0'
  );

  signal s2m : axi4_s2m_t(
    r(data(DATA_W-1 downto 0))
  ) := (
    awready => '0',
    wready  => '0',
    arready => '0',
    b       => (s_axi_bresp => (others => '0'), s_axi_bvalid => '0'),
    r       => (valid => '0', last => '0', resp => (others => '0'), data => (others => '0'))
  );

  signal rqst : ramface_rqst_t(
    addr(ADDR_W-1 downto 0),
    wren(BYTE_W-1 downto 0),
    data(DATA_W-1 downto 0)
  ) := (
    en   => '0',
    addr => (others => '0'),
    wren => (others => '0'),
    data => (others => '0')
  );
  signal rply : ramface_rply_t(
    data(DATA_W-1 downto 0)
  ) := (
    en   => '0',
    fail => '0',
    data => (others => '0')
  );

  signal rqst_read : std_ulogic;

begin

  rqst_read <= rqst.en and not (or rqst.wren);

  ------------------------------------------------------------------
  -- clock, stopped by the stimulus to end the simulation
  ------------------------------------------------------------------
  p_clk : process
  begin
    while not sim_end loop
      clk <= '0';
      wait for CLK_PERIOD/2;
      clk <= '1';
      wait for CLK_PERIOD/2;
    end loop;
    wait;
  end process;

  ------------------------------------------------------------------
  -- random ramface clock enable, only the enabled clock cycles count for
  -- the RAMFACE_LATENCY
  ------------------------------------------------------------------
  p_ce : process
    variable seed1_v : positive := 11;
    variable seed2_v : positive := 47;
    variable rnd_v : real;
  begin
    loop
      wait until falling_edge(clk);
      wait for T_SETUP;   -- well away from the times the stimulus is applied and sampled
      uniform(seed1_v, seed2_v, rnd_v);
      ce <= to_sl(rnd_v >= real(CE_STALL_PCT)/100.0);
    end loop;
  end process;

  ------------------------------------------------------------------
  -- axi4 master traffic generator
  ------------------------------------------------------------------
  p_stim : process
    type byte_vec_t is array (natural range <>) of std_ulogic_vector(7 downto 0);

    variable seed1_v : positive := 7;
    variable seed2_v : positive := 13;
    variable chk_v  : natural := 0;
    variable err_v  : natural := 0;
    variable mem_v  : byte_vec_t(0 to MEM_BYTES-1);

    ------------------------------------------------------------
    -- the stimulus is applied just after a clock edge and the bus is sampled just
    -- before the next clock edge, that way the test bench judges exactly the signal
    -- values that the dut judges with that clock edge
    ------------------------------------------------------------
    procedure tick(cycles_i : natural := 1) is
    begin
      for cyc in 1 to cycles_i loop
        wait until rising_edge(clk);
        wait for T_SETUP;   -- just after a clock edge
      end loop;
    end procedure;

    ------------------------------------------------------------
    -- sample_pt has to be called just after a clock edge, it stops one clock cycle
    -- later, just before the edge that transfers the data
    ------------------------------------------------------------
    procedure sample_pt is
    begin
      wait for CLK_PERIOD - 2*T_SETUP;
    end procedure;

    ------------------------------------------------------------
    procedure drive_pt is
    begin
      wait until rising_edge(clk);
      wait for T_SETUP;   -- just after a clock edge
    end procedure;

    ------------------------------------------------------------
    procedure rnd_real(rnd_o : out real) is
      variable rnd_v : real;
    begin
      uniform(seed1_v, seed2_v, rnd_v);
      rnd_o := rnd_v;
    end procedure;

    ------------------------------------------------------------
    function max_natural(num1_i : natural; num2_i : natural) return natural is
    begin
      if num1_i > num2_i then
        return num1_i;
      end if;
      return num2_i;
    end function;

    ------------------------------------------------------------
    function get_gap(rnd_i : real; len_i : natural) return natural is
    begin
      if rnd_i < STALL_P then
        return (integer(rnd_i*10000.0) mod len_i) + 1;
      end if;
      return 0;
    end function;

    ------------------------------------------------------------
    -- reference model
    ------------------------------------------------------------
    procedure ref_init is
    begin
      for b in 0 to MEM_BYTES-1 loop
        mem_v(b) := mem_init_byte(b);
      end loop;
    end procedure;

    procedure ref_wr(addr_i : natural; strb_i : std_ulogic_vector; data_i : std_ulogic_vector) is
      variable base_v : natural;
    begin
      -- write strobe bit b belongs to the byte lane b of the data bus, that is the
      -- byte at (address aligned down to the bus width) + b
      base_v := (addr_i/BYTE_W)*BYTE_W;
      for b in 0 to BYTE_W-1 loop
        if strb_i(b) = '1' then
          mem_v(base_v + b) := data_i(8*b+7 downto 8*b);
        end if;
      end loop;
    end procedure;

    impure function ref_word(word_i : natural) return std_ulogic_vector is
      variable data_v : std_ulogic_vector(DATA_W-1 downto 0);
    begin
      for b in 0 to BYTE_W-1 loop
        data_v(8*b+7 downto 8*b) := mem_v(word_i*BYTE_W + b);
      end loop;
      return data_v;
    end function;

    ------------------------------------------------------------
    procedure err(err_id_i : natural; msg_i : string) is
    begin
      report "ERROR("&natural'image(err_id_i)&"): "&msg_i severity ERROR;
      inc(err_v);
    end procedure;

    ------------------------------------------------------------
    -- write burst, the write address and the write data are presented at the
    -- same time, the AW, W and B handshakes are stalled randomly
    ------------------------------------------------------------
    procedure axi_wr(
      err_id_i : natural;
      addr_i   : natural;
      beats_i  : natural;
      size_i   : natural;
      data_i   : vec_slv_t;
      strb_i   : vec_slv_t
    ) is
      variable byte_addr_v : natural;
      variable beat_v      : natural := 0;
      variable gap_v       : natural := 0;
      variable b_gap_v     : natural := 0;
      variable rnd_v       : real;
      variable aw_done_v   : boolean := false;
      variable b_done_v    : boolean := false;
      variable hs_aw_v     : boolean;
      variable hs_w_v      : boolean;
      variable hs_b_v      : boolean;
    begin
      assert data_i'length >= beats_i and strb_i'length >= beats_i
        report "vector length mismatch" severity FAILURE;

      byte_addr_v := (addr_i/size_i)*size_i;   -- align down to the transfer size

      -- the stimulus is applied just after a clock edge, that way the edge that follows
      -- the stimulus change is always observed by the sampling of the next loop cycle
      drive_pt;
      m2s.aw.valid <= '1';
      m2s.aw.addr  <= to_slv(addr_i, ADDR_W);
      m2s.aw.len   <= to_slv(beats_i-1, AXI4_LEN_W);
      m2s.aw.size  <= to_slv(ceil_log2(size_i), AXI4_SIZE_W);
      m2s.w.valid  <= '1';
      m2s.w.data   <= data_i(0);
      m2s.w.strb   <= strb_i(0);
      m2s.w.last   <= to_sl(beats_i = 1);
      m2s.bready   <= '1';

      loop
        ------------------------------------------------------------
        ------------------------------------------------------------
        -- sample what the dut will transfer with the next clock edge
        ------------------------------------------------------------
        sample_pt;
        hs_aw_v := m2s.aw.valid = '1' and s2m.awready = '1';
        hs_w_v  := m2s.w.valid  = '1' and s2m.wready  = '1';
        hs_b_v  := s2m.b.s_axi_bvalid = '1' and m2s.bready = '1';
        drive_pt;

        ------------------------------------------------------------
        if hs_aw_v then
          m2s.aw.valid <= '0';
          aw_done_v := true;
        end if;

        if hs_w_v then
          ref_wr(byte_addr_v, strb_i(beat_v), data_i(beat_v));
          byte_addr_v := byte_addr_v + size_i;
          inc(beat_v);
          inc(chk_v);
          if beat_v < beats_i then
            rnd_real(rnd_v);
            gap_v := max_natural(gap_v, get_gap(rnd_v, 3));
          end if;
        end if;

        if hs_b_v then
          if s2m.b.s_axi_bresp /= AXI4_RESP_OKAY then
            err(err_id_i, "write response is not OKAY");
          end if;
          inc(chk_v);
          b_done_v := true;
          m2s.bready <= '0';
        end if;

        ------------------------------------------------------------
        -- present the next write data beat
        ------------------------------------------------------------
        if beat_v < beats_i then
          if gap_v > 0 then
            m2s.w.valid <= '0';
            gap_v := gap_v - 1;
          else
            m2s.w.valid <= '1';
            m2s.w.data  <= data_i(beat_v);
            m2s.w.strb  <= strb_i(beat_v);
            m2s.w.last  <= to_sl(beat_v = beats_i-1);
          end if;
        else
          m2s.w.valid <= '0';
        end if;

        ------------------------------------------------------------
        -- stall the write response from time to time
        ------------------------------------------------------------
        if not b_done_v then
          if b_gap_v > 0 then
            m2s.bready <= '0';
            b_gap_v := b_gap_v - 1;
          else
            m2s.bready <= '1';
            rnd_real(rnd_v);
            b_gap_v := get_gap(rnd_v, 4);
          end if;
        end if;

        ------------------------------------------------------------
        if aw_done_v and b_done_v then
          exit;
        end if;
      end loop;

      if beat_v /= beats_i then
        err(err_id_i, "only "&natural'image(beat_v)&" of "&natural'image(beats_i)&" write beats transferred");
      end if;
    end procedure;

    ------------------------------------------------------------
    -- read burst, every read data beat is checked against the reference model
    ------------------------------------------------------------
    procedure axi_rd(
      err_id_i : natural;
      addr_i   : natural;
      beats_i  : natural;
      size_i   : natural;
      perf_c   : boolean := false;   -- no read stalls, check the throughput
      rdy_gap_i : natural := 0       -- keep rready low for the first cycles
    ) is
      variable byte_addr_v : natural;
      variable beat_v      : natural := 0;
      variable gap_v       : natural := rdy_gap_i;   -- initial read data stall

      variable cyc_en_v    : natural := 0;           -- cycles the ramface interface was enabled

      variable rnd_v       : real;
      variable cyc_v       : natural := 0;
      variable hs_ar_v     : boolean;
      variable hs_r_v      : boolean;
      variable r_data_v    : std_ulogic_vector(DATA_W-1 downto 0);
      variable r_last_v    : std_ulogic;
      variable r_resp_v    : std_ulogic_vector(AXI4_RESP_W-1 downto 0);
    begin
      byte_addr_v := (addr_i/size_i)*size_i;   -- align down to the transfer size

      -- the stimulus is applied just after a clock edge, that way the edge that follows
      -- the stimulus change is always observed by the sampling of the next loop cycle
      drive_pt;
      m2s.ar.valid <= '1';
      m2s.ar.addr  <= to_slv(addr_i, ADDR_W);
      m2s.ar.len   <= to_slv(beats_i-1, AXI4_LEN_W);
      m2s.ar.size  <= to_slv(ceil_log2(size_i), AXI4_SIZE_W);
      m2s.rready   <= '0';

      loop
        ------------------------------------------------------------
        ------------------------------------------------------------
        -- sample what the dut will transfer with the next clock edge
        ------------------------------------------------------------
        sample_pt;
        hs_ar_v  := m2s.ar.valid = '1' and s2m.arready = '1';
        hs_r_v   := s2m.r.valid  = '1' and m2s.rready  = '1';
        r_data_v := s2m.r.data;
        r_last_v := s2m.r.last;
        r_resp_v := s2m.r.resp;
        drive_pt;

        ------------------------------------------------------------
        if hs_ar_v then
          m2s.ar.valid <= '0';
        end if;
        if hs_ar_v or beat_v > 0 then
          cyc_v := cyc_v + 1;
          if ce = '1' then
            cyc_en_v := cyc_en_v + 1;   -- only these cycles move the ramface requests on
          end if;
        end if;

        if hs_r_v then
          if r_resp_v /= AXI4_RESP_OKAY then
            err(err_id_i, "read response is not OKAY");
          end if;
          if r_last_v /= to_sl(beat_v = beats_i-1) then
            err(err_id_i, "RLAST is wrong at beat "&natural'image(beat_v));
          end if;
          if r_data_v /= ref_word(byte_addr_v/BYTE_W) then
            err(err_id_i, "read data mismatch at byte address "&natural'image(byte_addr_v));
          end if;
          byte_addr_v := byte_addr_v + size_i;
          inc(beat_v);
          inc(chk_v);
          if beat_v < beats_i then
            rnd_real(rnd_v);
            gap_v := max_natural(gap_v, get_gap(rnd_v, 3));
          end if;
        end if;

        ------------------------------------------------------------
        -- be ready for the next read data beat
        ------------------------------------------------------------
        if beat_v < beats_i and not perf_c and gap_v > 0 then
          m2s.rready <= '0';
          gap_v := gap_v - 1;
        else
          m2s.rready <= '1';
        end if;

        ------------------------------------------------------------
        if beat_v = beats_i then
          exit;
        end if;
      end loop;

      ------------------------------------------------------------
      -- no read data is allowed after the last beat of the burst
      ------------------------------------------------------------
      for idx in 1 to 4 loop
        if s2m.r.valid = '1' then
          err(err_id_i, "unexpected read data after the last beat");
          exit;
        end if;
        drive_pt;
      end loop;
      m2s.rready <= '0';

      if perf_c then
        report "INFO("&natural'image(err_id_i)&"): stall free read burst of "&natural'image(beats_i)
          &" beats with RAMFACE_LATENCY = "&natural'image(RAMFACE_LATENCY)
          &" took "&natural'image(cyc_v)&" cycles ("&natural'image(cyc_en_v)&" enabled)" severity NOTE;
        -- one request goes out per enabled cycle, so what matters are the enabled cycles
        -- (a design that does not overlap the reads would need beats*RAMFACE_LATENCY here)
        if cyc_en_v > beats_i + RAMFACE_LATENCY + PERF_SLACK then
          err(err_id_i, "read burst took more than "&natural'image(beats_i + RAMFACE_LATENCY + 4)&" enabled cycles");
        end if;
      end if;
    end procedure;

    ------------------------------------------------------------
    -- two read bursts back to back: the address of the second burst has to be
    -- accepted while the data of the first burst is still coming back
    ------------------------------------------------------------
    procedure axi_rd_twice(
      err_id_i  : natural;
      addr_a_i  : natural;
      beats_a_i : natural;
      addr_b_i  : natural;
      beats_b_i : natural;
      size_i    : natural
    ) is
      variable byte_addr_v : natural;
      variable beat_v      : natural := 0;
      variable beats_v     : natural;
      variable ar_cnt_v    : natural := 0;
      variable ar_b_early_v : boolean := false;
      variable hs_ar_v     : boolean;
      variable hs_r_v      : boolean;
      variable r_data_v    : std_ulogic_vector(DATA_W-1 downto 0);
      variable r_last_v    : std_ulogic;
    begin
      byte_addr_v := (addr_a_i/size_i)*size_i;
      beats_v     := beats_a_i + beats_b_i;

      -- the read data of the first burst is never stalled, so all its read
      -- requests get issued and the second address has to be accepted while the
      -- first burst is still returning data
      -- the stimulus is applied just after a clock edge, that way the edge that follows
      -- the stimulus change is always observed by the sampling of the next loop cycle
      drive_pt;
      m2s.ar.valid <= '1';
      m2s.ar.addr  <= to_slv(addr_a_i, ADDR_W);
      m2s.ar.len   <= to_slv(beats_a_i-1, AXI4_LEN_W);
      m2s.ar.size  <= to_slv(ceil_log2(size_i), AXI4_SIZE_W);
      m2s.rready   <= '1';

      loop
        sample_pt;
        hs_ar_v  := m2s.ar.valid = '1' and s2m.arready = '1';
        hs_r_v   := s2m.r.valid  = '1' and m2s.rready  = '1';
        r_data_v := s2m.r.data;
        r_last_v := s2m.r.last;
        drive_pt;

        if hs_ar_v then
          m2s.ar.valid <= '0';
          inc(ar_cnt_v);
          if ar_cnt_v = 2 then
            ar_b_early_v := beat_v < beats_a_i;
          else
            -- present the next address as soon as the first one is taken
            m2s.ar.valid <= '1';
            m2s.ar.addr  <= to_slv(addr_b_i, ADDR_W);
            m2s.ar.len   <= to_slv(beats_b_i-1, AXI4_LEN_W);
            m2s.ar.size  <= to_slv(ceil_log2(size_i), AXI4_SIZE_W);
          end if;
        end if;

        if hs_r_v then
          if r_last_v /= to_sl(beat_v = beats_a_i-1 or beat_v = beats_v-1) then
            err(err_id_i, "RLAST is wrong at beat "&natural'image(beat_v));
          end if;
          if r_data_v /= ref_word(byte_addr_v/BYTE_W) then
            err(err_id_i, "read data mismatch at byte address "&natural'image(byte_addr_v));
          end if;
          inc(beat_v);
          inc(chk_v);
          if beat_v = beats_a_i then
            -- the data of the second burst comes from its own address
            byte_addr_v := (addr_b_i/size_i)*size_i;
          else
            byte_addr_v := byte_addr_v + size_i;
          end if;
        end if;

        if beat_v = beats_v then
          exit;
        end if;
      end loop;

      if ar_cnt_v /= 2 then
        err(err_id_i, "only "&natural'image(ar_cnt_v)&" read addresses were accepted");
      elsif not ar_b_early_v then
        err(err_id_i, "the second read address was not accepted while the first burst was returning data");
      end if;
      m2s.rready <= '0';
    end procedure;

    ------------------------------------------------------------
    -- one read burst and one write burst at the same time
    ------------------------------------------------------------
    procedure axi_rd_wr(
      err_id_i     : natural;
      rd_addr_i    : natural;
      rd_beats_i   : natural;
      wr_addr_i    : natural;
      wr_beats_i   : natural;
      size_i       : natural;
      data_i       : vec_slv_t;
      strb_i       : vec_slv_t
    ) is
      variable rd_byte_addr_v : natural;
      variable wr_byte_addr_v : natural;
      variable rd_beat_v      : natural := 0;
      variable wr_beat_v      : natural := 0;
      variable aw_done_v      : boolean := false;
      variable b_done_v       : boolean := false;
      variable hs_ar_v, hs_aw_v, hs_w_v, hs_b_v, hs_r_v : boolean;
      variable r_data_v    : std_ulogic_vector(DATA_W-1 downto 0);
      variable r_last_v    : std_ulogic;
    begin
      rd_byte_addr_v := (rd_addr_i/size_i)*size_i;
      wr_byte_addr_v := (wr_addr_i/size_i)*size_i;

      -- the stimulus is applied just after a clock edge, that way the edge that follows
      -- the stimulus change is always observed by the sampling of the next loop cycle
      drive_pt;
      m2s.ar.valid <= '1';
      m2s.ar.addr  <= to_slv(rd_addr_i, ADDR_W);
      m2s.ar.len   <= to_slv(rd_beats_i-1, AXI4_LEN_W);
      m2s.ar.size  <= to_slv(ceil_log2(size_i), AXI4_SIZE_W);
      m2s.rready   <= '1';

      m2s.aw.valid <= '1';
      m2s.aw.addr  <= to_slv(wr_addr_i, ADDR_W);
      m2s.aw.len   <= to_slv(wr_beats_i-1, AXI4_LEN_W);
      m2s.aw.size  <= to_slv(ceil_log2(size_i), AXI4_SIZE_W);
      m2s.w.valid  <= '1';
      m2s.w.data   <= data_i(0);
      m2s.w.strb   <= strb_i(0);
      m2s.w.last   <= to_sl(wr_beats_i = 1);
      m2s.bready   <= '1';

      loop
        sample_pt;
        hs_ar_v  := m2s.ar.valid = '1' and s2m.arready = '1';
        hs_aw_v  := m2s.aw.valid = '1' and s2m.awready = '1';
        hs_w_v   := m2s.w.valid  = '1' and s2m.wready  = '1';
        hs_b_v   := s2m.b.s_axi_bvalid = '1' and m2s.bready = '1';
        hs_r_v   := s2m.r.valid  = '1' and m2s.rready  = '1';
        r_data_v := s2m.r.data;
        r_last_v := s2m.r.last;
        drive_pt;

        if hs_ar_v then
          m2s.ar.valid <= '0';
        end if;
        if hs_aw_v then
          m2s.aw.valid <= '0';
          aw_done_v := true;
        end if;

        if hs_w_v then
          ref_wr(wr_byte_addr_v, strb_i(wr_beat_v), data_i(wr_beat_v));
          wr_byte_addr_v := wr_byte_addr_v + size_i;
          inc(wr_beat_v);
          inc(chk_v);
          if wr_beat_v < wr_beats_i then
            m2s.w.data <= data_i(wr_beat_v);
            m2s.w.strb <= strb_i(wr_beat_v);
            m2s.w.last <= to_sl(wr_beat_v = wr_beats_i-1);
          else
            m2s.w.valid <= '0';
          end if;
        end if;

        if hs_b_v then
          b_done_v := true;
          m2s.bready <= '0';
          inc(chk_v);
        end if;

        if hs_r_v then
          if r_last_v /= to_sl(rd_beat_v = rd_beats_i-1) then
            err(err_id_i, "RLAST is wrong at beat "&natural'image(rd_beat_v));
          end if;
          if r_data_v /= ref_word(rd_byte_addr_v/BYTE_W) then
            err(err_id_i, "read data mismatch at byte address "&natural'image(rd_byte_addr_v));
          end if;
          rd_byte_addr_v := rd_byte_addr_v + size_i;
          inc(rd_beat_v);
          inc(chk_v);
          if rd_beat_v = rd_beats_i then
            m2s.rready <= '0';
          end if;
        end if;

        if aw_done_v and b_done_v and rd_beat_v = rd_beats_i then
          exit;
        end if;
      end loop;
    end procedure;

    ------------------------------------------------------------
    -- test helpers
    ------------------------------------------------------------
    variable data_v : vec_slv_t(0 to 255)(DATA_W-1 downto 0);
    variable strb_v : vec_slv_t(0 to 255)(BYTE_W-1 downto 0);
    variable rnd_v  : real;

    procedure set_beats(beats_i : natural; addr_i : natural; strb_all_c : boolean := true) is
    begin
      for beat in 0 to beats_i-1 loop
        for b in 0 to BYTE_W-1 loop
          data_v(beat)(8*b+7 downto 8*b) := to_slv(16#A0# + ((addr_i+beat*BYTE_W+b) mod 16#40#), 8);
          if strb_all_c then
            strb_v(beat)(b) := '1';
          else
            rnd_real(rnd_v);
            strb_v(beat)(b) := to_sl(rnd_v < 0.7);
          end if;
        end loop;
      end loop;
    end procedure;

    begin
      ref_init;
      tick(5);

      ------------------------------------------------------------
      -- 1: single beat read
      ------------------------------------------------------------
      axi_rd(1, 16#000#, 1, BYTE_W);

      ------------------------------------------------------------
      -- 2: incrementing read burst, multiple reads in flight at the same time
      ------------------------------------------------------------
      axi_rd(2, 16#004#, 16, BYTE_W, perf_c => true);

      ------------------------------------------------------------
      -- 3: write burst with random write strobes
      ------------------------------------------------------------
      set_beats(16, 16#100#, strb_all_c => false);
      axi_wr(3, 16#100#, 16, BYTE_W, data_v(0 to 15), strb_v(0 to 15));

      ------------------------------------------------------------
      -- 4: read back what has been written
      ------------------------------------------------------------
      axi_rd(4, 16#100#, 16, BYTE_W);

      ------------------------------------------------------------
      -- 5: unaligned write burst, the first beat uses the address aligned down
      --    to the transfer size and only the bytes above the start address
      ------------------------------------------------------------
      set_beats(4, 16#201#);
      strb_v(0) := (others => '1');
      strb_v(0)(0) := '0';
      axi_wr(5, 16#201#, 4, BYTE_W, data_v(0 to 3), strb_v(0 to 3));
      axi_rd(6, 16#200#, 5, BYTE_W);

      ------------------------------------------------------------
      -- 6: narrow transfers, one byte per beat
      ------------------------------------------------------------
      set_beats(8, 16#302#);
      for beat in 0 to 7 loop
        strb_v(beat) := (others => '0');
        strb_v(beat)((16#302# + beat) mod BYTE_W) := '1';
      end loop;
      axi_wr(7, 16#302#, 8, 1, data_v(0 to 7), strb_v(0 to 7));
      axi_rd(8, 16#302#, 8, 1);

      ------------------------------------------------------------
      -- 7: a write beat without any strobe set must not change the memory
      ------------------------------------------------------------
      set_beats(4, 16#400#);
      strb_v(2) := (others => '0');
      axi_wr(9, 16#400#, 4, BYTE_W, data_v(0 to 3), strb_v(0 to 3));
      axi_rd(10, 16#400#, 4, BYTE_W);

      ------------------------------------------------------------
      -- 8: maximum length bursts
      ------------------------------------------------------------
      set_beats(256, 16#000#);
      axi_wr(11, 16#000#, 256, BYTE_W, data_v(0 to 255), strb_v(0 to 255));
      axi_rd(12, 16#000#, 256, BYTE_W, perf_c => true);

      ------------------------------------------------------------
      -- 9: the next read address is accepted while the previous burst is
      --    still returning data
      ------------------------------------------------------------
      axi_rd_twice(13, 16#500#, 16, 16#540#, 8, BYTE_W);

      ------------------------------------------------------------
      -- 10: read and write burst at the same time
      ------------------------------------------------------------
      set_beats(64, 16#600#);
      axi_rd_wr(14, 16#100#, 16, 16#600#, 64, BYTE_W, data_v(0 to 63), strb_v(0 to 63));
      axi_rd(15, 16#600#, 64, BYTE_W);

      ------------------------------------------------------------
      ------------------------------------------------------------
      if err_v = 0 then
        report "PASSED with "&natural'image(chk_v)&" checks (RAMFACE_LATENCY = "&natural'image(RAMFACE_LATENCY)&")" severity NOTE;
      else
        report "FAILED with "&natural'image(err_v)&" errors and "&natural'image(chk_v)&" checks" severity NOTE;
      end if;
      assert err_v = 0
        report "skhd_axi4_ramface_ctrler test failed"
        severity FAILURE;

      sim_end <= true;
      wait;
    end process;

  ------------------------------------------------------------------
  -- check the ramface reply timing: a read reply has to follow its request
  -- exactly RAMFACE_LATENCY enabled clock cycles later
  ------------------------------------------------------------------
  p_chk : process(clk)
    variable en_v  : std_ulogic_vector(0 to RAMFACE_LATENCY) := (others => '0');
  begin
    if rising_edge(clk) then
      if ce = '1' then
        for idx in RAMFACE_LATENCY downto 1 loop
          en_v(idx) := en_v(idx-1);
        end loop;
        en_v(0) := rqst_read;

        assert rply.en = en_v(RAMFACE_LATENCY)
          report "ramface reply is not RAMFACE_LATENCY = "&natural'image(RAMFACE_LATENCY)
            &" enabled clock cycles after its request"
          severity FAILURE;
      end if;
    end if;
  end process;

  ------------------------------------------------------------------
  ------------------------------------------------------------------
  i_dut : entity work.skhd_axi4_ramface_ctrler
  generic map (
    ADDR_W          => ADDR_W,
    DATA_W          => DATA_W,
    RAMFACE_LATENCY => RAMFACE_LATENCY
  )
  port map (
    clk_i           => clk,
    s_axi4_m2s_i    => m2s,
    s_axi4_s2m_o    => s2m,
    ramface_ce_i    => ce,
    ramface_rqst_o  => rqst,
    ramface_rply_i  => rply
  );

  i_ramface_slave : entity work.tb_ramface_slave_model
  generic map (
    ADDR_W  => ADDR_W,
    DATA_W  => DATA_W,
    DEPTH   => MEM_WORDS,
    LATENCY => RAMFACE_LATENCY
  )
  port map (
    clk_i  => clk,
    ce_i   => ce,
    rqst_i => rqst,
    rply_o => rply
  );

end architecture;
