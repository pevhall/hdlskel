"""Tests for what the regio tcp servers do when the device can not do a read.

A failed read is the ``flag_error`` response of the protocol (an error head that
echoes the request, with no payload), and the connection stays open: the client
asked for an answer, it gets one. Before this the device exception escaped the
request loop and the client was dropped, so a client that read something the
backend did not have lost its connection (see also the same case in
`pip/regio_ui/tests/test_regio_ui_app.py`).

Run with: python3 -m pytest pip/regio/tests -q
"""

import asyncio
import socket
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'pip' / 'regio' / 'src'))

import regio.tcp_server_async_multi
import regio.tcp_server_single
from regio import Regio, RegioError                              # noqa: E402
from regio.tcp import (RPLY_HEAD_SIZE, RqstHead,                 # noqa: E402
                       pack_rqst_head, unpack_rply_head)


class RaisingDevice(Regio):
    """A device that can not answer a read (a tcp backend that reported an
    error, a cache without data at the address, ...)."""

    async def dev_write(self, addr : int, data : bytes) -> None:
        pass

    async def dev_read(self, addr : int, size : int) -> bytes:
        raise ValueError(f'no data at 0x{addr:x}')


class ShortDevice(Regio):
    """A device that answers with less data than asked for."""

    async def dev_write(self, addr : int, data : bytes) -> None:
        pass

    async def dev_read(self, addr : int, size : int) -> bytes:
        return bytes(size - 1)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def recv_exact(sock : socket.socket, n : int) -> bytes:
    data = bytearray()
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        assert chunk, 'the server closed the connection'
        data.extend(chunk)
    return bytes(data)


def read_request(addr : int, size : int) -> bytes:
    return pack_rqst_head(RqstHead(flag_we = False, size = size, addr = addr))


# ------------------------------------------------------------------ the device


def test_read_of_the_wrong_size_is_a_RegioError():
    """The amount of data a device answers with is an invariant of the
    interface, it is a named exception with a message (an `assert` had no
    message at all, the servers logged an empty error)."""
    async def read():
        return await ShortDevice().read(0x100, 4)

    with pytest.raises(RegioError, match = 'device returned 3 B for a read of 4 B at 0x100'):
        asyncio.run(read())


# ------------------------------------------------- the async multi client server


def test_multi_server_read_error_flags_and_keeps_the_connection():
    """A read the device can not do is answered with the error flag, the
    connection stays open for the next operation of the client."""
    async def run():
        port = free_port()
        server = regio.tcp_server_async_multi.RegioTcpServer(RaisingDevice(),
                                                             host = '127.0.0.1', port = port)
        task = asyncio.ensure_future(server.start())
        await asyncio.sleep(0.1)
        try:
            reader, writer = await asyncio.open_connection('127.0.0.1', port)
            try:
                writer.write(read_request(0x300, 2))
                await writer.drain()
                head = unpack_rply_head(await reader.readexactly(RPLY_HEAD_SIZE))
                # unpack_rply_head refuses anything but the reply sync byte
                assert head.flag_error
                # the reply echoes the request, the client checks it
                assert head.size == 2 and head.addr == 0x300
                # nothing to read, no payload, and the connection is still open
                writer.write(read_request(0x400, 4))
                await writer.drain()
                head = unpack_rply_head(await reader.readexactly(RPLY_HEAD_SIZE))
                assert head.flag_error and head.addr == 0x400
            finally:
                writer.close()
        finally:
            server.stop()
            await task

    asyncio.run(run())


def test_multi_server_write_error_drops_the_connection():
    """The protocol has no response for a write, so a client whose write the
    device refused has nothing to be told with: the connection is dropped, that
    is the only signal there is, and it does not kill the server."""
    class FailingWriteDevice(RaisingDevice):
        async def dev_write(self, addr : int, data : bytes) -> None:
            raise ValueError('write not allowed')

    async def run():
        port = free_port()
        server = regio.tcp_server_async_multi.RegioTcpServer(FailingWriteDevice(),
                                                             host = '127.0.0.1', port = port)
        task = asyncio.ensure_future(server.start())
        await asyncio.sleep(0.1)
        try:
            reader, writer = await asyncio.open_connection('127.0.0.1', port)
            try:
                writer.write(pack_rqst_head(RqstHead(flag_we = True, size = 2, addr = 0x100)) + b'\x11\x22')
                await writer.drain()
                with pytest.raises(asyncio.IncompleteReadError):
                    await asyncio.wait_for(reader.readexactly(RPLY_HEAD_SIZE), timeout = 5)
            finally:
                writer.close()
        finally:
            server.stop()
            await task

    asyncio.run(run())


# -------------------------------------------------- the single client server


def test_single_server_read_error_flags_and_keeps_the_connection():
    """Same protocol behaviour for the server the testbenches use (it blocks in
    `recv`, so it runs in its own thread here like it runs in the simulator)."""
    port = free_port()
    server = regio.tcp_server_single.RegioTcpServer(RaisingDevice(),
                                                    host = '127.0.0.1', port = port)
    thread = threading.Thread(target = lambda: asyncio.run(server.start()), daemon = True)
    thread.start()

    with socket.create_connection(('127.0.0.1', port), timeout = 10) as sock:
        sock.sendall(read_request(0x300, 2))
        head = unpack_rply_head(recv_exact(sock, RPLY_HEAD_SIZE))
        assert head.flag_error
        assert head.size == 2 and head.addr == 0x300
        # still the same connection, the next request is answered too
        sock.sendall(read_request(0x400, 4))
        head = unpack_rply_head(recv_exact(sock, RPLY_HEAD_SIZE))
        assert head.flag_error and head.addr == 0x400
