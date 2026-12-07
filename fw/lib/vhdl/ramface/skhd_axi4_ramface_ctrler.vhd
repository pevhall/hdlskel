library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.skhd_basic_pkg.all;

use work.skhd_ramface_pkg.all;
use work.skhd_axi4_pkg.all;

entity skhd_axi4_ramface_ctrler is
  generic (
    ADDR_W  : natural;
    DATA_W  : natural;

    RAMFACE_LATENCY : natural
  );
  port (
    clk_i : in  std_ulogic;

    s_axi4_m2s_i : in  axi4_m2s_t(
      aw(addr(ADDR_W-1 downto 0)),
      w(strb(DATA_W/8-1 downto 0),
        data(DATA_W  -1 downto 0)
      ),
      ar(addr(ADDR_W-1 downto 0))
    );
    s_axi4_s2m_o : out axi4_s2m_t (
      r(data(DATA_W-1 downto 0))
    );

    ramface_ce_i : in std_ulogic := '1';
    ramface_rqst_o : out ramface_rqst_t(
      addr(ADDR_W-1 downto 0),
      wren(DATA_W/8-1 downto 0),
      data(DATA_W-1 downto 0)
    );
    ramface_rply_i : in  ramface_rply_t(
      data(DATA_W-1 downto 0)
    )

  );
end entity;

--------------------------------------------------------------------------------
-- AXI4 slave driving a ramface master interface.
--
-- Address and data
-- * The AXI4 address is a byte address, the ramface address addresses one DATA_W wide
--   word:  ramface_addr = axi_byte_addr / (DATA_W/8)
-- * A burst beat is always a single ramface access. The byte lanes of the AXI data bus
--   and the write enables (and therefore also the bytes) of a ramface word are the same
--   thing, so narrow and unaligned transfers need no data alignment logic at all: the
--   address of a beat is aligned down to its transfer size, which keeps the beat inside
--   one ramface word, and the bytes the master did not ask for are simply ignored by it.
-- * Only incrementing (INCR) bursts are supported, that is all the skhd_axi4_pkg interface
--   exposes (see AXI4_BURST_INC).
--
-- Read path
-- * One ramface request per enabled clock cycle, inside a burst the requests go out back
--   to back, so up to RAMFACE_LATENCY reads are in flight at the same time.
-- * A ramface read reply shows up exactly RAMFACE_LATENCY *enabled* clock cycles (see
--   ramface_ce_i) after the cycle its request was presented in. The replies therefore
--   come back in request order and a simple delay line is enough to know which reply is
--   valid, no reply tagging or lookup is needed.
-- * The ramface interface has no back pressure, so a request is only issued when a slot
--   in the reply buffer is free. A stalling master (RREADY low) can this way never make a
--   read reply get lost, it just stops the requests from being issued.
-- * ramface_rply_i.fail is reported back as RRESP = SLVERR, everything else is OKAY.
--
-- Write path
-- * One write burst is handled at a time (AW, then its W beats, then B), BRESP is always
--   OKAY. WSTRB maps directly onto the ramface write enables, a beat without any strobe
--   set does not access the ramface at all.
--
-- Clock enable
-- * ramface_ce_i = '0' freezes the ramface interface: no request can be handed over and
--   no reply can be collected. No new work (AW, W, AR) is accepted while it is frozen,
--   keeping READY low is always allowed. Whatever already made it into the AXI side of
--   the module (reply buffer, R channel, B channel) keeps working while ramface_ce_i is
--   '0'; the VALID signals of this module are not gated by ramface_ce_i and stay asserted
--   until the corresponding READY comes up.
--
-- No reset is needed, all state machines and counters start up in their idle state.
--------------------------------------------------------------------------------

architecture rtl of skhd_axi4_ramface_ctrler is

  use work.skhd_vec_pkg.all;

  --------------------------------------------------------------------------
  -- local constants
  --------------------------------------------------------------------------
  constant BYTE_W     : natural := DATA_W/8;               -- byte lanes of the data bus (= ramface wren width)
  constant WORD_SHIFT : natural := ceil_log2(BYTE_W);      -- byte address bits that select a byte inside a ramface word
  constant MAX_BEATS  : natural := 2**AXI4_LEN_W;          -- longest burst the interface can describe
  -- cycles between issuing a read request and the slot of that request becoming free again:
  -- RAMFACE_LATENCY until the reply is there, one cycle to buffer it, one cycle to move it
  -- out of the buffer and one cycle until the freed slot is seen by the request logic
  constant R_RTS      : natural := RAMFACE_LATENCY + 4;
  constant R_SLOTS    : natural := R_RTS + 1;              -- read requests that can be outstanding, one more than the round trip, so that one request can be issued every cycle
  constant RPLY_W     : natural := DATA_W + 2;             -- reply buffer entry: last & fail & data

  --------------------------------------------------------------------------
  -- write address (AW) channel
  --------------------------------------------------------------------------
  signal z_aw_hold      : std_ulogic := '0';                          -- burst is in progress, aw info is held
  signal z_aw_byte_addr : unsigned(ADDR_W-1 downto 0) := (others => '0');  -- byte address of the next beat
  signal z_aw_byte_incr : unsigned(ADDR_W-1 downto 0) := (others => '0');  -- byte address increment per beat

  --------------------------------------------------------------------------
  -- write response (B) channel
  --------------------------------------------------------------------------
  signal z_b_valid : std_ulogic := '0';

  --------------------------------------------------------------------------
  -- read address (AR) channel and read burst engine
  --------------------------------------------------------------------------
  signal z_ar_byte_addr : unsigned(ADDR_W-1 downto 0) := (others => '0');
  signal z_ar_byte_incr : unsigned(ADDR_W-1 downto 0) := (others => '0');
  signal z_rd_beats     : natural range 0 to MAX_BEATS := 0;      -- beats left to issue to the ramface
  signal z_rd_outst     : natural range 0 to R_SLOTS := 0;      -- replies in flight plus replies waiting in the buffer

  -- z_rd_pipe_v(k)/z_rd_pipe_last(k) are valid k enabled cycles after the request has been
  -- issued (one cycle before it is presented on ramface_rqst_o), so index RAMFACE_LATENCY
  -- lines up exactly with the reply of that request
  signal z_rd_pipe_v    : std_ulogic_vector(0 to RAMFACE_LATENCY) := (others => '0');
  signal z_rd_pipe_last : std_ulogic_vector(0 to RAMFACE_LATENCY) := (others => '0');

  --------------------------------------------------------------------------
  -- read reply buffer (written by the delay line, read by the R channel)
  --------------------------------------------------------------------------
  signal z_rply_buf   : vec_slv_t(0 to R_SLOTS-1)(RPLY_W-1 downto 0) := (others => (others => '0'));
  signal z_buf_wr_idx : natural range 0 to R_SLOTS-1 := 0;
  signal z_buf_rd_idx : natural range 0 to R_SLOTS-1 := 0;
  signal z_buf_cnt    : natural range 0 to R_SLOTS := 0;

  --------------------------------------------------------------------------
  -- read data (R) channel output register
  --------------------------------------------------------------------------
  signal z_r_valid : std_ulogic := '0';
  signal z_r_last  : std_ulogic := '0';
  signal z_r_fail  : std_ulogic := '0';
  signal z_r_data  : std_ulogic_vector(DATA_W-1 downto 0) := (others => '0');

  --------------------------------------------------------------------------
  -- ramface request port arbitration (only one request per cycle)
  --------------------------------------------------------------------------
  signal rd_want, wr_want : std_ulogic;
  signal rd_gnt,  wr_gnt  : std_ulogic;
  signal z_port_rd_owner  : std_ulogic := '0';      -- who wins when both paths want the port ('1' = read path)

  signal z_rqst : ramface_rqst_t(
    addr(ADDR_W-1 downto 0),
    wren(BYTE_W-1 downto 0),
    data(DATA_W-1 downto 0)
  ) := (
    en   => '0',
    addr => (others => '0'),
    wren => (others => '0'),
    data => (others => '0')
  );

  --------------------------------------------------------------------------
  -- channel handshakes
  --------------------------------------------------------------------------
  signal ar_hs, aw_hs, w_hs, r_hs, b_hs : std_ulogic;
  signal arready, awready, wready       : std_ulogic;

  signal rd_issue, wr_issue : std_ulogic;   -- a ramface request is issued with this clock edge

  signal rply_v : std_ulogic;   -- reply of the oldest outstanding read request is present this cycle
  signal buf_pop: std_ulogic;   -- reply buffer entry is moved to the R channel output register

begin

  assert DATA_W mod 8 = 0
    report "DATA_W must be a multiple of 8"
    severity FAILURE;

  assert is_power_of_2(BYTE_W)
    report "DATA_W/8 must be a power of 2, it is "&integer'image(BYTE_W)
    severity FAILURE;

  -- the request is registered before it goes out to the ramface, so the shortest reply
  -- that can be modelled is the one that comes back one enabled cycle later
  assert RAMFACE_LATENCY >= 1
    report "RAMFACE_LATENCY must be at least 1, it is "&natural'image(RAMFACE_LATENCY)
    severity FAILURE;

  --------------------------------------------------------------------------
  -- AXI4 channel handshakes
  --
  -- A destination is allowed to wait for VALID before asserting READY, but VALID never
  -- depends on READY (see "Introduction to AMBA AXI4", channel transfer rules).
  --
  -- ramface_ce_i = '0' freezes the ramface interface, no request can be handed over and no
  -- reply can be collected. Therefore no new work (AW, W, AR) is accepted while the ramface
  -- interface is frozen - keeping READY low is always allowed. Everything that is already
  -- in the AXI side of this module (read reply buffer, R and B channel) keeps working while
  -- ramface_ce_i = '0', the VALID signals of this module are not gated by ramface_ce_i and
  -- stay asserted until the corresponding READY comes up.
  --------------------------------------------------------------------------
  -- a new read address is taken as soon as all beats of the previous burst have been
  -- issued to the ramface, the replies stay in order so the bursts cannot get mixed up
  arready <= ramface_ce_i and to_sl(z_rd_beats = 0);
  -- one write burst (and one write response) at the time
  awready <= ramface_ce_i and to_sl(z_aw_hold = '0' and z_b_valid = '0');
  wready  <= wr_gnt and ramface_ce_i;

  ar_hs <= s_axi4_m2s_i.ar.valid and arready;
  aw_hs <= s_axi4_m2s_i.aw.valid and awready;
  w_hs  <= s_axi4_m2s_i.w.valid  and wready;
  r_hs  <= z_r_valid             and s_axi4_m2s_i.rready;
  b_hs  <= z_b_valid             and s_axi4_m2s_i.bready;

  s_axi4_s2m_o.arready <= arready;
  s_axi4_s2m_o.awready <= awready;
  s_axi4_s2m_o.wready  <= wready;

  s_axi4_s2m_o.b.s_axi_bvalid                <= z_b_valid;
  s_axi4_s2m_o.b.s_axi_bresp                 <= AXI4_RESP_OKAY;

  s_axi4_s2m_o.r.valid <= z_r_valid;
  s_axi4_s2m_o.r.last  <= z_r_last;
  s_axi4_s2m_o.r.data  <= z_r_data;
  s_axi4_s2m_o.r.resp  <= AXI4_RESP_OKAY when z_r_fail = '0' else AXI4_RESP_SLVERR;

  --------------------------------------------------------------------------
  -- ramface request port arbitration
  -- The read path cannot be stalled once a request is issued to the ramface, the write
  -- path can (WREADY), so on contention the port is given to one of them and the
  -- ownership is toggled to prevent starvation of either path.
  --------------------------------------------------------------------------
  rd_want <= to_sl(z_rd_beats > 0 and z_rd_outst < R_SLOTS);
  wr_want <= z_aw_hold and s_axi4_m2s_i.w.valid;

  rd_gnt <= rd_want and (not wr_want or z_port_rd_owner);
  wr_gnt <= wr_want and not rd_gnt;

  -- these are the requests that are really handed over to the ramface with the current clock edge
  rd_issue <= rd_gnt and ramface_ce_i;
  wr_issue <= wr_gnt and ramface_ce_i;

  --------------------------------------------------------------------------
  -- ramface request
  --------------------------------------------------------------------------
  ramface_rqst_o <= z_rqst;

  process(clk_i)
  begin
    if rising_edge(clk_i) then
      if ramface_ce_i = '1' then

        if rd_want = '1' and wr_want = '1' then
          z_port_rd_owner <= not z_port_rd_owner;
        end if;

        -- a write beat without any strobe set does not need a ramface access
        z_rqst.en <= rd_issue or (wr_issue and (or s_axi4_m2s_i.w.strb));

        if wr_issue = '1' then
          z_rqst.addr <= resize(shift_right(z_aw_byte_addr, WORD_SHIFT), ADDR_W);
          z_rqst.wren <= s_axi4_m2s_i.w.strb;
          z_rqst.data <= s_axi4_m2s_i.w.data;
        else
          z_rqst.addr <= resize(shift_right(z_ar_byte_addr, WORD_SHIFT), ADDR_W);
          z_rqst.wren <= (others => '0');
          z_rqst.data <= (others => '0');
        end if;

      end if;
    end if;
  end process;

  --------------------------------------------------------------------------
  -- write path (AW, W and B channels)
  -- AW, W handshakes can only happen when ramface_ce_i = '1' (see the READY signals), so
  -- this process does not need to be gated as a whole, the B channel is independent from
  -- the ramface clock enable.
  --------------------------------------------------------------------------
  process(clk_i)
    variable size_v : natural;
    variable incr_v : unsigned(ADDR_W-1 downto 0);
  begin
    if rising_edge(clk_i) then

      ------------------------------------------------------------
      -- write address channel
      -- the first beat of a burst uses the address aligned down to the
      -- transfer size, the write strobes select the valid bytes
      ------------------------------------------------------------
      if aw_hs = '1' then
        size_v := to_integer(unsigned(s_axi4_m2s_i.aw.size));
        if size_v > WORD_SHIFT then
          -- a transfer bigger than the data bus is not allowed, treat it as full width
          report "AxSIZE "&natural'image(size_v)&" is bigger than the data bus, using "&natural'image(WORD_SHIFT) severity WARNING;
          size_v := WORD_SHIFT;
        end if;
        incr_v := shift_left(to_unsigned(1, ADDR_W), size_v);
        z_aw_hold      <= '1';
        z_aw_byte_incr <= incr_v;
        z_aw_byte_addr <= unsigned(s_axi4_m2s_i.aw.addr) and not (incr_v - 1);
      end if;

      ------------------------------------------------------------
      -- write data channel
      -- one W beat is one ramface write access, WSTRB maps directly onto the
      -- ramface write enables because the master aligns the data on the bus
      ------------------------------------------------------------
      if w_hs = '1' then
        z_aw_byte_addr <= z_aw_byte_addr + z_aw_byte_incr;
        if s_axi4_m2s_i.w.last = '1' then
          z_aw_hold <= '0';
        end if;
      end if;

      ------------------------------------------------------------
      -- write response channel
      -- BVALID is never asserted before the WLAST transfer (AXI4 channel dependency)
      ------------------------------------------------------------
      if b_hs = '1' then
        z_b_valid <= '0';
      end if;
      if w_hs = '1' and s_axi4_m2s_i.w.last = '1' then
        z_b_valid <= '1';
      end if;

    end if;
  end process;

  --------------------------------------------------------------------------
  -- read path (AR, R channels and the ramface reply tracking)
  --------------------------------------------------------------------------
  rply_v  <= z_rd_pipe_v(RAMFACE_LATENCY);
  buf_pop <= to_sl(z_buf_cnt > 0 and (z_r_valid = '0' or r_hs = '1'));

  process(clk_i)
    variable size_v : natural;
    variable incr_v : unsigned(ADDR_W-1 downto 0);
  begin
    if rising_edge(clk_i) then

      ------------------------------------------------------------
      -- read address channel (ar_hs goes up with ramface_ce_i = '1' only and only
      -- when no beat of the previous burst is left to issue, so ar_hs and rd_issue
      -- can never be active at the same time)
      ------------------------------------------------------------
      if ar_hs = '1' then
        size_v := to_integer(unsigned(s_axi4_m2s_i.ar.size));
        if size_v > WORD_SHIFT then
          -- a transfer bigger than the data bus is not allowed, treat it as full width
          report "AxSIZE "&natural'image(size_v)&" is bigger than the data bus, using "&natural'image(WORD_SHIFT) severity WARNING;
          size_v := WORD_SHIFT;
        end if;
        incr_v := shift_left(to_unsigned(1, ADDR_W), size_v);
        z_ar_byte_incr <= incr_v;
        z_ar_byte_addr <= unsigned(s_axi4_m2s_i.ar.addr) and not (incr_v - 1);
        z_rd_beats     <= to_integer(unsigned(s_axi4_m2s_i.ar.len)) + 1;
      end if;

      ------------------------------------------------------------
      -- issue the read requests, one per enabled cycle
      ------------------------------------------------------------
      if rd_issue = '1' then
        z_ar_byte_addr <= z_ar_byte_addr + z_ar_byte_incr;
        z_rd_beats     <= z_rd_beats - 1;
      end if;

      ------------------------------------------------------------
      -- reply tracking delay line, RAMFACE_LATENCY enabled cycles later the reply is there
      ------------------------------------------------------------
      if ramface_ce_i = '1' then
        z_rd_pipe_v(0)    <= rd_issue;
        z_rd_pipe_last(0) <= rd_issue and to_sl(z_rd_beats = 1);
        for idx in 1 to RAMFACE_LATENCY loop
          z_rd_pipe_v(idx)    <= z_rd_pipe_v(idx-1);
          z_rd_pipe_last(idx) <= z_rd_pipe_last(idx-1);
        end loop;
      end if;

      ------------------------------------------------------------
      -- push the arriving reply into the reply buffer
      -- the reply is held by the ramface slave as long as ramface_ce_i = '0'
      ------------------------------------------------------------
      if rply_v = '1' and ramface_ce_i = '1' then
        z_rply_buf(z_buf_wr_idx) <= z_rd_pipe_last(RAMFACE_LATENCY)
                                  & ramface_rply_i.fail
                                  & ramface_rply_i.data;
        if z_buf_wr_idx = R_SLOTS-1 then
          z_buf_wr_idx <= 0;
        else
          z_buf_wr_idx <= z_buf_wr_idx + 1;
        end if;
      end if;

      ------------------------------------------------------------
      -- pop a reply into the R channel output register, this is independent from
      -- ramface_ce_i, the master can pick up read data even while the ramface is frozen
      ------------------------------------------------------------
      if buf_pop = '1' then
        z_r_valid <= '1';
        z_r_last  <= z_rply_buf(z_buf_rd_idx)(RPLY_W-1);
        z_r_fail  <= z_rply_buf(z_buf_rd_idx)(RPLY_W-2);
        z_r_data  <= z_rply_buf(z_buf_rd_idx)(DATA_W-1 downto 0);
        if z_buf_rd_idx = R_SLOTS-1 then
          z_buf_rd_idx <= 0;
        else
          z_buf_rd_idx <= z_buf_rd_idx + 1;
        end if;
      elsif r_hs = '1' then
        z_r_valid <= '0';
      end if;

      ------------------------------------------------------------
      -- outstanding read requests and reply buffer occupancy
      -- a request slot is freed as soon as its reply leaves the buffer towards the R
      -- channel, that way one request can be issued every single (enabled) cycle. The
      -- R channel output register holds the beat until the master picks it up, so a
      -- stalling master still stops the requests from being issued.
      ------------------------------------------------------------
      z_rd_outst <= z_rd_outst + to_int(to_bool(rd_issue)) - to_int(to_bool(buf_pop));
      z_buf_cnt  <= z_buf_cnt  + to_int(to_bool(rply_v and ramface_ce_i)) - to_int(to_bool(buf_pop));

      ------------------------------------------------------------
      ------------------------------------------------------------
      assert rply_v = '0' or ramface_ce_i = '0' or ramface_rply_i.en = '1'
        report "No ramface read reply at the expected cycle (RAMFACE_LATENCY = "&natural'image(RAMFACE_LATENCY)&")"
        severity WARNING;

    end if;
  end process;

end architecture;
