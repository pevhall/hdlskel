
import argparse
from pathlib import Path

from regio.regio import REGIO_MTU_DEFAULT
from . import Regio
from .tcp import PORT_DEFAULT
from .options import RegioOptions

def auto_int(s : str) -> int:
    return int(s, 0)

def add_parser_args(parser : argparse.ArgumentParser):
    parser.add_argument(
        "-i", "--host",
        type=str,
        default="127.0.0.1",
        help="Connect to SKMap TCP Regio server"
    )

    # no short form and not a bare `--file`: the option is specific (it loads
    # a regio cache file) and it is primarily a debug feature, see the help
    parser.add_argument(
        "--load-cache-file",
        type=Path,
        help="Take inputs from a SKMap regio cache file (.skelregio) instead of "
             "connecting to a TCP server. Primarily a debug feature: the cache "
             "replays a captured register dump (written with skmap "
             "--read-into-regio-cache-file), there is no firmware behind it and "
             "writes only update the in-memory cache"
    )

    # --- Normal arguments ---
    parser.add_argument(
        "-p", "--port",
        type=auto_int,
        default=PORT_DEFAULT,
        help=f"SKMap TCP Regio server's port" # number (default: {PORT_DEFAULT})"
    )

    parser.add_argument(
        "--debug-print-regio",
        action="store_true",
        help="If true, print all regio operations"
    )
    parser.add_argument(
        "--mtu",
        type=auto_int,
        default=(REGIO_MTU_DEFAULT),
        help=f"Maximum Transmission Unit, used to split operation (default: {REGIO_MTU_DEFAULT})"
    )

async def make_regio_from_args(args) -> Regio:
    regio_options = RegioOptions()

    if args.load_cache_file is not None:
        regio_options.load_cache_file = args.load_cache_file
    elif args.host is not None:
        regio_options.tcp_host = args.host
        if args.port is not None:
            regio_options.tcp_port = args.port
    regio_options.mtu = args.mtu

    regio_options.check()
    rio = await regio_options.make_regio()
    if args.debug_print_regio:
        rio.log_regio = True
    return rio

