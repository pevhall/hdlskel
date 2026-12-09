from enum import Enum, auto, IntEnum
from typing import Optional, Type, Literal, Union
from abc import ABC, abstractmethod
from pathlib import Path

import rich
from rich.tree import Tree

from .console import console
from .logging import get_logger
from .regio import Regio
from .regio import cache as regio_cache
from .head import Head, SIZE_HEAD, SIZE_WORD, SYNC
from .basic_types import Acc, Ass, ValueKind, ValueType, value_type_u8, value_type_x32, SKMAP_VER_STR, SKMAP_VER_MAJOR, SKMAP_VER_MINOR, SKMAP_VER_PATCH
from .basic import ceil_log2, ceil_div, ceil_multiple, promote_to_sw_w, bytes_to_list_int, list_int_to_bytes, cast_uint_to_sint, to_rich_str
from .reg import Reg, RegVec, RegK, RegVecK, RegFlags, RegFlagsK, RFlag
from .external_mem import ExternalMem, ExternalMemCached, external_mem_cast_to_derived_if_possible
from .reg_map_table import RegMapTable

# class Fmt(Enum):
#     default = auto()
#     hex = auto()
#

RegKTypes = Union[RegK, RegFlagsK]

log = get_logger(__name__)

class Module(ABC):

    def __init__(self, regio : Regio, addr : int, module_head : Head, module_data : bytearray, maximum_external_mem_cache_size : int = 1024*1024, allow_unknowen : bool = False):
        self._regio     = regio
        self._base_addr = addr
        self._head      = module_head
        self._cache     = module_data
        # Propagated to all kids, so a whole tree of unregistered modules can
        # be parsed (as ModuleUnkowen) instead of raising.
        self._allow_unknowen = allow_unknowen
        self._kid_addrs= [0] * self._head.len_kids
        self._kids     : list[Optional['Module']] = [None] * self._head.len_kids
        self._arr_reg_k   : list[RegKTypes] = []
        self._arr_reg_var : list[Reg]  = []
        self._arr_reg_var_ass : list[Reg] = []
        # self.map_reg_k   : dict[str, RegKTypes] = {}
        # self.map_reg_var : dict[str, Reg]  = {}
        self._use_cache = False
        self._byte_align = 1

        assert(self._head.sync == SYNC)

        self._byte_idx = SIZE_HEAD

        for kk in range(self._head.len_kids):
            self._kid_addrs[kk] = int.from_bytes(module_data[self._byte_idx:self._byte_idx+SIZE_WORD], byteorder='little')
            self._byte_idx += SIZE_WORD
            assert self._kid_addrs[kk] != 0, "addr 0 should never be a kid"
        # if 0 and len(self._kid_addrs) > 0:
        #     print(f'kids = {[hex(a) for a in self._kid_addrs]}')

        byte_idx_sub_end = self._byte_idx + self._head.len_sub*SIZE_WORD

        class SubID(IntEnum):
            PAD = 0x00
            BYTE_ALIGN = 0x1A
            EXTERNAL_MEM = 0x3B

        sub_byte_align = self._byte_align
        self._arr_external_mem : list[ExternalMem] = []
        while self._byte_idx < byte_idx_sub_end:
            # sub_id : int = int.from_bytes(module_data[self.byte_idx:self.byte_idx+1])
            sub_id = module_data[self._byte_idx]
            match sub_id:
                case SubID.PAD:
                    break
                case SubID.BYTE_ALIGN:
                    sub_byte_align = module_data[self._byte_idx+1]
                    # print(f'sub_head BYTE_ALIGN = {sub_byte_align=}')
                    log.info(f'sub_head BYTE_ALIGN = {sub_byte_align=}')
                    assert sub_byte_align.bit_count() == 1, "assume a power of 2"
                    self._byte_idx += SIZE_WORD
                case SubID.EXTERNAL_MEM:
                    acc_int    = module_data[self._byte_idx+1]
                    acc = Acc(acc_int)
                    b          = module_data[self._byte_idx+4:self._byte_idx+8]
                    base_addr  = int.from_bytes(b, byteorder='little')
                    b          = module_data[self._byte_idx+8:self._byte_idx+12]
                    size_bytes = int.from_bytes(b, byteorder='little')
                    if size_bytes <= maximum_external_mem_cache_size:
                        mem = ExternalMemCached(self._regio, base_addr, size_bytes, acc)
                    else:
                        log.warning("Module %s at addr %d, will not cache external mem %d, as size to large got %d B",
                                     self.name(), addr, len(self._arr_external_mem), size_bytes)
                        mem = ExternalMem(self._regio, base_addr, size_bytes, acc)
                    self._arr_external_mem.append(mem)
                    log.info(f'sub_head EXTERNAL_MEM: {base_addr=}, {size_bytes=}, {acc=}')
                    self._byte_idx += 3 * SIZE_WORD
                case _:
                    raise Exception(f"Unkowen {hex(sub_id)=}")

        self._byte_idx = byte_idx_sub_end

        byte_idx_expected = self._byte_idx + self._head.len_k * SIZE_WORD
        self._init_reg_map_k()
        self._byte_idx = ceil_div(self._byte_idx, SIZE_WORD) * SIZE_WORD
        # print(f'{byte_idx_expected=} {self.byte_idx=}, {self.head.len_k=}')
        assert(byte_idx_expected == self._byte_idx)

        self._base_addr_var = self._byte_idx + self._base_addr
        self._size_var = self._head.len_var * SIZE_WORD
        assert self._base_addr_var == self.base_addr_k + self.size_k, \
               'the variable registers have to follow the constant registers'
        assert len(self._cache) == self._head.module_size(), \
               'the cache of the module is the whole module, head included'
        byte_idx_expected = self._byte_idx + self._size_var

        self._byte_align = sub_byte_align
        self._init_reg_map_var()
        # print(f'{byte_idx_expected=} {self.byte_idx=}, {self.head.len_var=}')
        self._byte_idx = ceil_div(self._byte_idx, SIZE_WORD) * SIZE_WORD
        assert byte_idx_expected == self._byte_idx, f'head var len = {self._head.len_var=}, map var len {self._byte_idx/SIZE_WORD-self._base_addr_var/SIZE_WORD}'

        self._init_external_mem()
        for ii in range(len(self._arr_external_mem)):
            self._arr_external_mem[ii] = external_mem_cast_to_derived_if_possible(self._arr_external_mem[ii])

        self._init_finialise()

    def _cache_addr(self, addr:int) -> int:
        return addr - self._base_addr

    @property
    def base_addr(self) -> int:
        return self._base_addr

    @property
    def use_cache(self) -> bool:
        return self._use_cache

    @use_cache.setter
    def use_cache(self, use_cache : bool) :
        self._use_cache = use_cache

    @property
    def arr_reg_k(self) -> list[RegKTypes]:
        return self._arr_reg_k

    @property
    def arr_reg_var(self) -> list[Reg]:
        return self._arr_reg_var

    @property
    def arr_external_mem(self) -> list[ExternalMem]:
        return self._arr_external_mem

    @property
    def len_external_mem(self) -> int:
        return len(self._arr_external_mem)

    def external_mem_at(self, idx : int) -> ExternalMem:
        return self._arr_external_mem[idx] #type:ignore

    @property
    def all_kids_initialised(self) -> bool:
        return None not in self._kids

    async def kid_at(self, idx : int) -> 'Module':
        if self._kids[idx] is None:
            self._kids[idx] = await make_module(self._regio, self._kid_addrs[idx], allow_unknowen=self._allow_unknowen)

        kid = self._kids[idx]
        assert kid is not None
        return kid

    async def kids(self) -> list['Module']:
        for idx in range(self.len_kids):
            await self.kid_at(idx)
        # self._kids : list['Module']
        return self._kids # type: ignore

    def kids_cached(self) -> list[Optional['Module']]:
        # self._kids : list[Optional['Module']]
        return self._kids

    def kids_with_class_cached(self, clss) -> list['Module']:
        kids = []
        for k in self._kids:
            if isinstance(k, clss):
                kids.append(k)
        return kids

    def only_kid_with_class_cached(self, clss) -> 'Module':
        k = self.kids_with_class_cached(clss)
        assert(len(k) == 1)
        return k[0]

    @property
    def len_kids(self) -> int:
        return self._head.len_kids

    def read_cached(self, addr:int, size : int) -> bytes:
        cache_addr = self._cache_addr(addr)
        ba = self._cache[cache_addr:cache_addr + size]
        # print(f'{ba=}, {addr=}, {cache_addr=}, {size=}')
        return bytes(ba)

    def write_bytes_cached(self, addr:int, b:bytes):
        cache_addr = self._cache_addr(addr)
        self._cache[cache_addr:cache_addr + len(b)] = b

    def _byte_align_size(self, size:int, addr:Optional[int] = None):
        if addr is not None:
            assert addr % self._byte_align == 0
        return ceil_multiple(size, self._byte_align)

    async def read_bytes(self, addr:int, size : int) -> bytes:
        if self._use_cache:
            return self.read_cached(addr, size)
        else:
            op_size = self._byte_align_size(size, addr=addr)
            b = await self._regio.read(addr, op_size)
            self.write_bytes_cached(addr, b)
            # self.cache[cache_addr:cache_addr + size] = b[:size]
            return b[:size]

    async def write_bytes(self, addr:int, b : bytes):
        # print(f'self.regio.write({addr}, {b})')
        self.write_bytes_cached(addr, b)
        if not self._use_cache:
            op_size = self._byte_align_size(len(b), addr=addr)
            await self._regio.write(addr, self.read_cached(addr, op_size))

    async def read_all(self, read_external_mem_cache : bool = False, skip_self : bool = False):
        assert not self._use_cache
        if not skip_self:
            _ = await self.read_bytes(self._base_addr_var, self._size_var)
        if read_external_mem_cache:
            for mem in self._arr_external_mem:
                if isinstance(mem, ExternalMemCached):
                    await mem.read(0, mem.size)

    async def read_all_tree(self, read_external_mem_cache : bool = True, skip_self = False):
        await self.read_all(read_external_mem_cache, skip_self=skip_self)
        for kid in await self.kids():
            await kid.read_all_tree(read_external_mem_cache)
    @property
    def _cache_offset_var(self) -> int:
        return self._head.addr_offset_var

    # --- the regions of the module in the regio space ----------------------
    #
    # The head of the module says where everything is (the properties of `Head`
    # are offsets from the base address of the module):
    #
    #   base_addr      head, kid addresses, sub head
    #   base_addr_k    the constant (k) registers,   size_k   = len_k   * 4
    #   base_addr_var  the variable (var) registers, size_var = len_var * 4
    #
    # The variables come last, right after the constants.

    @property
    def base_addr_var(self) -> int:
        """Regio address of the variable (var) registers of the module"""
        return self._base_addr_var

    @property
    def size_var(self) -> int:
        """Size in bytes of the region of the variable (var) registers"""
        return self._size_var

    @property
    def base_addr_k(self) -> int:
        """Regio address of the constant (k) registers of the module"""
        return self._base_addr + self._head.addr_offset_k

    @property
    def size_k(self) -> int:
        """Size in bytes of the region of the constant (k) registers, 0 when the
        module has no constant"""
        return self._head.len_k * SIZE_WORD

    def copy_cache_var(self) -> bytearray:
        """Copy of the cached bytes of the variable (var) registers, the region
        that starts at :attr:`base_addr_var`.

        It is what the module knows about its variables, nothing is read from
        the regio, see :meth:`read_cached_into_regio_cache`.
        """
        return bytearray(self._cache[self._cache_offset_var : self._cache_offset_var + self._size_var])

    def set_cache_var(self, cache_var : bytes):
        """Replace the cached bytes of the variable (var) registers, the other
        way of :meth:`copy_cache_var` (the regio is not written, see
        :meth:`write_cache` for that).

        The size has to be the size of the region, :meth:`write_regio_cache_cached`
        is the way of taking the bytes from a :class:`regio.cache.RegioCache`.
        """
        if len(cache_var) != self._size_var:
            raise ValueError(f'{self.name()} at {hex(self._base_addr)}: the cache of the '
                             f'variables takes {self._size_var} B, got {len(cache_var)} B')
        self._cache[self._cache_offset_var : self._cache_offset_var + self._size_var] = cache_var

    # --- snapshot / restore of the modules with a regio cache ---------------
    #
    # `read_cached_into_regio_cache` takes the state of a module (or of a whole
    # tree) into a `regio.cache.RegioCache`, changes are made, and
    # `write_regio_cache_cached` puts the module back the way it was, in the cache
    # of the software, `write_regio_cache` also in the device. The snapshot can be
    # the whole module or only its variables (`include_const = False`), a restore
    # only takes the variables back. A cache that holds constants is checked
    # against the module, the constants do not change.

    def read_cached_into_regio_cache(self, r_cache : regio_cache.RegioCache, include_const = True, include_external_mem : bool = True):
        """Snapshot of what the module has cached into `r_cache`, at the addresses
        the registers have in the regio space. Nothing is read from the device,
        it is what the module knows already (`read_all` is what reads it).

        With `include_const = False` only the variable (var) registers go in the
        cache, the head and the constants stay out of it. That is the snapshot to
        come back to before changing a module, :meth:`write_regio_cache_cached`
        takes the variables out of it again. A snapshot of the whole module works
        as well, the restore only writes the variables back.

        The external memories are not part of the module (they are the interfaces
        the head declares), `include_external_mem` says whether they go in too.
        """
        if include_const:
            r_cache.cache_write(self._base_addr, bytes(self._cache))
        else:
            r_cache.cache_write(self._base_addr_var, bytes(self.copy_cache_var()))

        if include_external_mem:
            for mem in self.arr_external_mem:
                if not isinstance(mem, ExternalMemCached):
                    log.warning("%s at %d, mem interface has not been cached (probably too large)",
                                    self.name(), self._base_addr)
                    continue
                if not mem.cache_loaded:
                    log.warning("%s at %d, mem interface has not yet been read.\n"
                        +"   needs to be read first before extracting the cache.",
                                    self.name(), self._base_addr)
                    continue
                r_cache.cache_write(mem.base_addr, mem.read_cached(0, mem.size))

    def read_cached_into_regio_cache_tree(self, r_cache : regio_cache.RegioCache, include_const = True, include_external_mem : bool = True):
        """Snapshot of the module and of all its kids, see
        :meth:`read_cached_into_regio_cache`.

        A kid that has not been made yet is not in the snapshot, a snapshot of a
        whole tree wants `make_tree` first (the same rule as
        `read_cache_tree_write_to_file`).
        """
        self.read_cached_into_regio_cache(r_cache, include_const = include_const,
                                          include_external_mem = include_external_mem)
        for kid in self.kids_cached():
            if kid is None:
                log.warning("%s at %d, kid not yet inialised wil not be in the regio cache",
                            self.name(), self._base_addr)
                continue
            kid.read_cached_into_regio_cache_tree(r_cache, include_const = include_const,
                                                  include_external_mem = include_external_mem)

    def _check_cache_regio_const(self, cache_regio : regio_cache.RegioCache):
        """Refuse a `cache_regio` whose constants are not the ones of the module.

        Only the bytes of the constant region the cache holds are looked at, a
        snapshot of the variables alone has none of them and passes. The first
        byte that is not the same is pointed at, so a cache that is a snapshot of
        another module (or of a recipe that changed) says which constant it is.
        """
        for addr, data in cache_regio.region_parts(self.base_addr_k, self.size_k):
            cache_addr = addr - self._base_addr
            own = bytes(self._cache[cache_addr : cache_addr + len(data)])
            if own == data:
                continue
            # the first byte that is not the same, to point at the constant
            diff = next(b for b in range(len(data)) if own[b] != data[b])
            raise ValueError(
                f'{self.name()} at {hex(self._base_addr)}: the regio cache has another '
                f'constant than the module, at {hex(addr)} the cache has 0x{data[diff]:02x} '
                f'and the module has 0x{own[diff]:02x}. The constants do not change, the '
                f'cache is not a snapshot of this module (another module at the same '
                f'address, a recipe that changed without regenerating the module, ...)')

    async def write_cache(self):
        cache_addr = self._cache_addr(self._base_addr_var)
        assert not self._use_cache
        await self.write_bytes(self._base_addr_var, bytes(self._cache[cache_addr:cache_addr+self._size_var]))

    def write_regio_cache_cached(self, cache_regio : regio_cache.RegioCache) -> bool:
        """Write the variable (var) registers of the module from `cache_regio`
        into the cache of the module, the other way of
        :meth:`read_cached_into_regio_cache`.

        Only the cache is written, the registers of the device are not (a write
        is per register, or the whole cache with `write_cache`). The values read
        back from the module (see `read_all`) are the ones of the cache, so a
        `read_bytes` after this gives the values of the snapshot.

        Returns True when the module found its variables in `cache_regio`, False
        when `cache_regio` has nothing for the module, which is left as it is (a
        module without variables has nothing to restore and gives False too).

        Raises `ValueError` when `cache_regio` holds only part of the variables
        (half a module is not a state to go back to), or when it holds constants
        of the module with another value than the module has: the constants do
        not change, so a cache like that is not a snapshot of this module and
        writing its variables would put values in registers they are not for.
        """
        self._check_cache_regio_const(cache_regio)

        parts = cache_regio.region_parts(self._base_addr_var, self._size_var)
        if not parts:
            log.info("%s at %d, nothing for the variables at %s in the regio cache, module left as it is",
                     self.name(), self._base_addr, hex(self._base_addr_var))
            return False
        done_size = sum(len(data) for _, data in parts)
        if done_size != self._size_var:
            raise ValueError(f'{self.name()} at {hex(self._base_addr)}: the regio cache has '
                             f'{done_size} of the {self._size_var} B of variable registers at '
                             f'{hex(self._base_addr_var)}, it is not a snapshot of the module')

        for part_addr, data in parts:
            cache_addr = self._cache_addr(part_addr)
            self._cache[cache_addr : cache_addr + len(data)] = data
        return True

    def _write_regio_cache_cached_tree_list(self, cache_regio : regio_cache.RegioCache,
                                            walked : list) -> list:
        """Walk the module and its kids, every one of them taking its variables
        from `cache_regio` when it finds them there.

        Returns the modules that were restored, `walked` gets every module of the
        tree (the memories of a module are written from a snapshot even when the
        module has no variables in it). A kid that has not been made yet is
        skipped with a warning (`make_tree` first).

        No device is written here, so a whole tree can be checked before anything
        is written, see :meth:`write_regio_cache_tree`.
        """
        walked.append(self)
        restored = [self] if self.write_regio_cache_cached(cache_regio) else []
        for kid in self.kids_cached():
            if kid is None:
                log.warning("%s at %d, kid not yet inialised wil not be written from the regio cache",
                            self.name(), self._base_addr)
                continue
            restored += kid._write_regio_cache_cached_tree_list(cache_regio, walked)
        return restored

    def write_regio_cache_cached_tree(self, cache_regio : regio_cache.RegioCache) -> int:
        """Put the module and all its kids back in the state `cache_regio`
        describes, every module taking its variables from it when it has them,
        see :meth:`write_regio_cache_cached`.

        A kid that has not been made yet is skipped (`make_tree` first, like
        everywhere else a tree is walked without reading the regio).

        Returns the number of modules that found their variables in
        `cache_regio`, less than the number of modules of the tree says that some
        of them were not in the snapshot.
        """
        return len(self._write_regio_cache_cached_tree_list(cache_regio, []))

    async def write_var_regs_to_regio(self) -> int:
        """Write to the device the value the cache of the module holds for every
        variable register the software can write, one register at a time.

        Which registers those are is `Acc.sw_writable` (rw and wt): the constants
        and the read only registers cannot be written, a `read clear` register
        only takes a clear (the value a snapshot holds for one goes in the cache of
        the software, see :meth:`write_regio_cache_cached`, not in the device) and
        `na` is the place holder of a register of a module that is not known. A
        write of the whole variable region (`write_cache`) writes over all of them,
        which is why a restore from a snapshot goes register by register.

        Returns the number of registers written.
        """
        done_n = 0
        for reg in self._arr_reg_var:
            if reg.acc.sw_writable is not True:
                continue
            await reg.write_bytes(reg.read_bytes_cached())
            done_n += 1
        return done_n

    async def write_external_mem_from_regio_cache(self, cache_regio : regio_cache.RegioCache) -> int:
        """Write to the device the bytes `cache_regio` holds for the external
        memories the software can write, the same rule as the registers:
        `Acc.sw_writable` (rw and wt) leaves the constants, the read only
        memories, the read clear ones and the `na` of a module that is not known
        alone (see :meth:`write_var_regs_to_regio`).

        A memory the cache has nothing for is left as it is, one it has only part
        of is written only in that part. The cache of a memory is written with the
        device, so what the module reads back is what was written.

        Returns the number of memories written.
        """
        done_n = 0
        for mem in self._arr_external_mem:
            if mem.acc.sw_writable is not True:
                continue
            parts = cache_regio.region_parts(mem.base_addr, mem.size)
            if not parts:
                continue
            for part_addr, data in parts:
                await mem.dev_write(part_addr - mem.base_addr, data)
            log.info("%s at %d, wrote %d B of external mem %s at %s from the regio cache",
                     self.name(), self._base_addr,
                     sum(len(data) for _, data in parts), mem.name, hex(mem.base_addr))
            done_n += 1
        return done_n

    async def write_regio_cache(self, cache_regio : regio_cache.RegioCache) -> bool:
        """Restore the module from `cache_regio` and write it to the device, the
        other way of :meth:`read_cached_into_regio_cache`.

        :meth:`write_regio_cache_cached` checks the snapshot and fills the cache of
        the module, then the registers the software can write go to the device one
        by one (`write_var_regs_to_regio`) and with them the bytes the snapshot has
        for the external memories (`write_external_mem_from_regio_cache`).

        Returns True when the module found its variables in `cache_regio`, False
        when it had nothing for them, then no register is written (the memories
        still are, they are regions of their own).
        """
        restored = self.write_regio_cache_cached(cache_regio)
        if restored:
            await self.write_var_regs_to_regio()
        await self.write_external_mem_from_regio_cache(cache_regio)
        return restored

    async def write_regio_cache_tree(self, cache_regio : regio_cache.RegioCache) -> int:
        """Restore the module and all its kids from `cache_regio` and write them
        to the device, see :meth:`write_regio_cache` and
        :meth:`write_regio_cache_cached_tree`.

        Every module of the tree is checked before anything is written to a
        device: a cache that is not a snapshot of this tree (a module with only
        part of its variables, a constant with another value) raises and leaves
        the devices as they are. The memories of a module are written when the
        cache has bytes for them, also when the module has no variables in it.

        Returns the number of modules whose variables were restored and written.
        """
        walked : list[Module] = []
        restored = self._write_regio_cache_cached_tree_list(cache_regio, walked)
        for module in restored:
            await module.write_var_regs_to_regio()
        for module in walked:
            await module.write_external_mem_from_regio_cache(cache_regio)
        return len(restored)

    def _byte_idx_add_reg(self, reg):
        self._byte_idx += reg.size

    def _byte_aligment_from_val_width(self, width): 
        val_sw_bytes = promote_to_sw_w(width)//8
        align_bytes = max(self._byte_align, val_sw_bytes)
        return align_bytes

    def _byte_idx_align_addr_width(self, width):
        if width == 0:
            return 0
        align_bytes = self._byte_aligment_from_val_width(width)
        self._byte_idx = ceil_multiple(self._byte_idx, align_bytes)

    def _add_reg_k(self, reg : RegKTypes):
        self._byte_idx_align_addr_width(reg.value_type.width)
        reg.addr = self._byte_idx + self._base_addr
        self._arr_reg_k.append(reg)
        if reg.v_check is not None:
            # A constant is normally not checked, a recipe `v_check` opts this
            # register into the assert scan (see check_assert_cached), which
            # validates the value the firmware reported
            self._arr_reg_var_ass.append(reg)
        # self.map_reg_k[reg.name] = reg
        self._byte_idx_add_reg(reg)
        self._byte_idx_align_addr_width(reg.value_type.width)

    def _add_reg_var(self, reg : Reg):
        self._byte_idx_align_addr_width(reg.value_type.width)

        reg.addr = self._byte_idx + self._base_addr
        self._arr_reg_var.append(reg)
        if reg.has_ass():
            self._arr_reg_var_ass.append(reg)
        # self.map_reg_var[reg.name] = reg
        self._byte_idx_add_reg(reg)

        self._byte_idx_align_addr_width(reg.value_type.width)
        # print(f'map var {reg.name} at {self.byte_idx=} {self.byte_align=} {reg.value_type.width=}')

    def write_zero_all_rc_cached(self):
        # Only the `rc` registers (like the async version): a write of zero
        # to a register the software can not write (ro, na, a k) would stop
        # on the acc check of write_bytes_cached
        for reg_var in self._arr_reg_var:
            if reg_var.acc == Acc.rc:
                reg_var.write_zero_cached()

    async def write_zero_all_rc(self):
        for reg_var in self._arr_reg_var:
            if reg_var.acc == Acc.rc:
                await reg_var.write_zero()

    @classmethod
    @abstractmethod
    def name(cls) -> str:
        pass

    @classmethod
    @abstractmethod
    def id(cls) -> str:
        pass

    @classmethod
    @abstractmethod
    def version(cls) -> int:
        pass

    @classmethod
    @abstractmethod
    def checksum(cls) -> int:
        pass

    @classmethod
    @abstractmethod
    def skmap_ver_major(cls) -> int:
        pass

    @classmethod
    @abstractmethod
    def skmap_ver_minor(cls) -> int:
        pass

    @classmethod
    @abstractmethod
    def skmap_ver_patch(cls) -> int:
        pass

    @classmethod
    @abstractmethod
    def skmap_ver_str(cls) -> str:
        pass


    @abstractmethod
    def _init_reg_map_k(self) -> None:
        pass

    @abstractmethod
    def _init_reg_map_var(self) -> None:
        assert self.len_external_mem == 0, 'Unexpected external_mem detected'

    def _init_external_mem(self) -> None:
        pass

    def _init_finialise(self) -> None:
        pass

    def print_reg_map_cached(self) :
        table = RegMapTable(title=self.info_line_str())
        table.add_module(self)
        table.print()

    def info_line_str(self) -> str:
        return f"{hex(self._base_addr)} {self.name()} {self._head}"

    async def make_kids(self):
        await self.kids()

    async def make_tree(self):
        for k in await self.kids():
            await k.make_tree()

    def _print_tree_cached_walk(self, tree):
        for mem in self.arr_external_mem:
            tree.add("📔 "+to_rich_str(hex(mem.base_addr), 'green')+" "
                + to_rich_str(mem.name, 'cyan') + to_rich_str(f" {mem.acc} {mem.size} B", 'blue') )
        for ii, kid in enumerate(self._kids):
            if kid is None:
                tree.add(f"📕 {to_rich_str(hex(self._kid_addrs[ii]),'green')}"
                    + to_rich_str('Uninitalised module', 'red'))
            else:
                kid._print_tree_cached_branch(tree)

    def to_one_line_rich_str(self):
        return f"📘 {to_rich_str(hex(self._base_addr), 'green')} "\
            + f"{to_rich_str(self.name(), 'cyan')} "\
            + f"{to_rich_str(str(self._head),'blue')}"

    def _print_tree_cached_branch(self, tree):
        branch = tree.add(self.to_one_line_rich_str(), guide_style="bold bright_blue")
        self._print_tree_cached_walk(branch)

    def print_tree_cached(self):
        tree = Tree(self.to_one_line_rich_str(), guide_style="bold bright_blue")
        self._print_tree_cached_walk(tree)
        rich.print(tree)


        # print(indent+self.info_line_str())
        # indent = '  ─ '+indent
        # for ii, kid in enumerate(self._kids):
        #     if kid is None:
        #         print (f'{indent} {self._kid_addrs[ii]} Uninitalised')
        #     else:
        #         kid.print_tree_cached(indent)

    def check_assert_cached(self, log_ass : Ass = Ass.none, log_f : list[Union[RFlag, Reg]] = []) -> Ass:
        ass = Ass.none
        for reg in self._arr_reg_var_ass:
            f_ass = reg.ass_check_cached(log_ass, log_f)
            if f_ass >= ass:
                ass = f_ass
        return ass

    def check_assert_tree_cached(self, log_ass : Ass = Ass.none, log_f : list[Union[RFlag, Reg]] = []) -> Ass:
        ass = self.check_assert_cached(log_ass, log_f)
        for kid in self.kids_cached():
            assert kid is not None
            ass_kid = kid.check_assert_tree_cached(log_ass, log_f)
            if ass_kid > ass:
                ass = ass_kid
        return ass

    async def clear_assert(self):
        for reg_f in self._arr_reg_var_ass:
            reg_f_ass = reg_f.ass_check_cached()
            if reg_f_ass >= Ass.debug:
                # print(f'{reg_f_ass=}')
                if reg_f.acc == Acc.rc:
                    await reg_f.write_zero()

    async def clear_assert_tree(self):
        await self.clear_assert()
        for k in await self.kids():
            await k.clear_assert_tree()

    async def clear_reg_rc(self):
        for regv in self._arr_reg_var:
            if regv.acc == Acc.rc:
                await regv.write_zero()

    async def clear_reg_rc_tree(self):
        await self.clear_reg_rc()
        for k in await self.kids():
            await k.clear_reg_rc_tree()

    def read_cache_tree_write_to_file(self, path : Path):
        """Write a snapshot of the whole tree to a file, every module with its
        head, its constants, its variables and its external memories (a file made
        here can be read back with `make_module`, see
        :class:`regio.cache.RegioCache`).
        """
        r_cache = regio_cache.RegioCache()
        self.read_cached_into_regio_cache_tree(r_cache)
        r_cache.save_to_file(path)


class ModuleUnkowen(Module):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    @classmethod
    def name(cls) -> str:
        return "Unkowen";

    @classmethod
    def id(cls) -> str:
        assert False

    @classmethod
    def version(cls) -> int:
        assert False

    @classmethod
    def checksum(cls) -> int:
        assert False

    @classmethod
    def skmap_ver_major(cls) -> int:
        return SKMAP_VER_MAJOR

    @classmethod
    def skmap_ver_minor(cls) -> int:
        return SKMAP_VER_MINOR

    @classmethod
    def skmap_ver_patch(cls) -> int:
        return SKMAP_VER_PATCH

    @classmethod
    def skmap_ver_str(cls) -> str:
        return SKMAP_VER_STR

    def _init_reg_map_k(self):
        for ii in range(self._head.len_k):
            reg = RegK(self, name=f'UNKOWN_K_{ii}', value_type=value_type_x32, desc=f"Unkowen constant {ii}")
            self._add_reg_k(reg)

    def _init_reg_map_var(self):
        for ii in range(self._head.len_var):
            reg = Reg(self, name=f'UNKOWN_VAR_{ii}', value_type=value_type_x32, desc=f"Unkowen variable {ii}", acc=Acc.na)
            self._add_reg_var(reg)


# def singleton(cls):
#     instances = {}
#
#     def get_instance(*args, **kwargs):
#         if cls not in instances:
#             instances[cls] = cls(*args, **kwargs)
#         return instances[cls]
#
#     return get_instance
#
# @singleton
class ModuleFactory():

    def __init__(self):
        self.lookup : dict[str, dict[int, Type[Module]]] = {}

    def register_module(self, module_class : Type[Module]):
        if module_class.id() not in self.lookup:
            self.lookup[module_class.id()] = {}
        module_lookup = self.lookup[module_class.id()]

        assert module_class.version() not in module_lookup
        module_lookup[module_class.version()] = module_class

    async def make_module(self, regio : Regio, addr : int, allow_unknowen = False) -> Module:
        head_data = await regio.read(addr, SIZE_HEAD)
        module_head = Head(head_data, addr)
        # print(f'{module_head=}')
        module_size = module_head.module_size()
        module_data = bytearray(head_data + await regio.read(addr+SIZE_HEAD, module_size-SIZE_HEAD))
        # print(f"{module_data=}")
        if module_head.id in self.lookup:
            module_lookup = self.lookup[module_head.id]
            if module_head.version in module_lookup:
                module_class = module_lookup[module_head.version]
                if module_head.checksum == module_class.checksum():
                    if module_class.skmap_ver_major() != SKMAP_VER_MAJOR:
                        log.error("SKMAP major version missmatch module has %s, expected %s",
                                      module_class.skmap_ver_str(), SKMAP_VER_STR)
                    if module_class.skmap_ver_minor() > SKMAP_VER_MINOR:
                        log.error("SKMAP minor version missmatch module has %s, expected %s",
                                      module_class.skmap_ver_str(), SKMAP_VER_STR)
                    elif module_class.skmap_ver_minor() != SKMAP_VER_MINOR:
                        log.info("SKMAP minor version missmatch module has %s, expected %s",
                                      module_class.skmap_ver_str(), SKMAP_VER_STR)
                    if module_class.skmap_ver_patch() != SKMAP_VER_PATCH:
                        log.debug("SKMAP patch version missmatch module has %s, expected %s",
                                      module_class.skmap_ver_str(), SKMAP_VER_STR)
                    log.info('Creating module (head =  %s)', module_head)
                    return module_class(regio, addr, module_head, module_data, allow_unknowen=allow_unknowen)
                else:
                    log.error('Bad check sum for %s v%d, module_head.checksum =  %s, module_class.checksum = %s', module_class.name(), module_class.version(), hex(module_head.checksum), hex(module_class.checksum()))
        else:
            log.error('Cannot find module, Unkowen ID (head: %s) ', module_head)

        if allow_unknowen:
            log.warning("Return Unkowen module - see previouse warnings")
            return ModuleUnkowen(regio, addr, module_head, module_data, allow_unknowen=allow_unknowen)
        else:
            raise Exception("Unkowen modules not allowed, raising error, see previouse errors")

#nasty hack to get around singleton not working
import builtins
if not hasattr(builtins, 'hdlskel_skmap_module_factory_singleton'):
    builtins.hdlskel_skmap_module_factory_singleton = ModuleFactory() #type: ignore
factory = builtins.hdlskel_skmap_module_factory_singleton #type: ignore


async def make_module(regio_inst : Regio, addr : int, allow_unknowen = False) -> Module:
    return await factory.make_module(regio_inst, addr, allow_unknowen)

def register_Module(module_class : Type[Module]):
    factory.register_module(module_class)

