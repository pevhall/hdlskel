#            ╓──────────┬──────────┬──────────┬──────────┐
#            ║  Byte 0  │  Byte 1  │  Byte 2  │  Byte 3  │
# ╒══════════╬══════════╧══════════╧══════════╧══════════╡
# │  Word 0  ║                                           │
# ├──────────╢                    ID                     │
# │  Word 1  ║                                           │
# ├──────────╫──────────┬──────────┬─────────────────────┤
# │  Word 2  ║   Sync   │ Ver Flags│       Checksum      │
# ├──────────╫──────────┼──────────┼──────────┬──────────┤
# │  Word 3  ║ Len_Kids │ Len_Sub  │  Len_K   │  Len_Var │
# └──────────╨──────────┴──────────┴──────────┴──────────┘

from dataclasses import dataclass
from typing import Optional

SIZE_WORD       : int = 4
SIZE_HEAD_WORDS : int = 4
SIZE_HEAD       : int = SIZE_HEAD_WORDS * SIZE_WORD
SIZE_ID         : int = 8
SIZE_CHECKSUM   : int = 2
SYNC            : int = 0xD8
VERSION_BITS    : int = 4
FLAGS_BITS      : int = 4


def get_id_str( id : bytes, base_addr : Optional[int] = None ):
    # The fixed width id is zero padded, trim the padding. An all zero id
    # means there is no module at the address (nothing was read), that is a
    # ValueError and not a bare assert (the C++ id_to_str gives an empty
    # string for it)
    l = len(id)
    while id[l-1] == 0:
        l -= 1
        if l == 0:
            addr_str = '' if base_addr is None else f' at address 0x{base_addr:x}'
            raise ValueError(f'ID read{addr_str} is all zero')
    return id[:l].decode()

@dataclass
class Head:

    id        : str
    version   : int
    flags     : int
    checksum  : int
    len_kids  : int
    len_sub   : int
    len_k     : int
    len_var   : int


    def __init__(self, data : bytes, base_addr : Optional[int] = None):
        self.id        = get_id_str(data[0:SIZE_ID], base_addr)
        ii = SIZE_ID;
        self.sync      = data[ii]; ii += 1
        # Low nibble is the version, high nibble is reserved flags
        # (must be zero currently) - mirrors Head::version()/flags() in
        # sw/lib/cpp/skmap/include/hdlskel/skmap/head.hpp
        version_flags = data[ii]; ii += 1
        self.version   = version_flags & ((1 << VERSION_BITS) - 1)
        self.flags     = version_flags >> VERSION_BITS
        assert self.flags == 0, "Head flags are reserved and must be zero"
        self.checksum  = int.from_bytes(data[ii:ii+SIZE_CHECKSUM], byteorder='little')
        ii += SIZE_CHECKSUM
        self.len_kids  = data[ii]; ii += 1
        self.len_sub   = data[ii]; ii += 1
        self.len_k     = data[ii]; ii += 1
        self.len_var   = data[ii]; ii += 1
        # print(f'{data=}, {self.len_var=}')

    def valid_sync(self):
        return self.sync == SYNC

    def valid(self):
        return self.valid_sync()

    def __repr__(self) -> str:
        if not self.valid_sync():
            return f"{{BAD id={self.id.encode()}, {self.sync}}}"
        return f"{{{self.id}, v{self.version}, c={self.checksum_str()} l={self.len_sub}s+{self.len_kids}c+{self.len_k}k+{self.len_var}v}}"

    def checksum_str(self) -> str:
        return f'{self.checksum:0{SIZE_CHECKSUM}X}'

    def module_size_words(self) -> int:
        return SIZE_HEAD_WORDS + self.len_sub + self.len_kids + self.len_k + self.len_var

    def module_size(self) -> int:
        return self.module_size_words() * SIZE_WORD

    @property
    def addr_offset_kids(self) -> int:
        """ address offset from base address where kid addresses start (in bytes) """
        return SIZE_HEAD

    @property
    def addr_offset_sub(self) -> int:
        """ address offset from base address where skmap sub head start (in bytes) """
        return self.addr_offset_kids + self.len_kids*SIZE_WORD

    @property
    def addr_offset_k(self) -> int:
        """ address offset from base address where k (constant / generic) registers start (in bytes) """
        return self.addr_offset_sub + self.len_sub*SIZE_WORD

    @property
    def addr_offset_var(self) -> int:
        """ address offset from base address where var (variable) registers start (in bytes) """
        return self.addr_offset_k + self.len_k*SIZE_WORD
