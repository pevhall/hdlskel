"""
Logging of the skmap library.

skmap does not log with the module level functions of :mod:`logging`
(:func:`logging.info`, :func:`logging.warning`, ...), those go through the root
logger, the one every other library and the application itself share. Every
message of skmap goes through the logger named :data:`LOGGER_NAME` instead, so:

- an application sets the verbosity of the skmap library alone with
  :func:`set_level` (:func:`set_verbosity` for the ``-v`` / ``-vv`` style of
  the skmap apps), without touching the level of the rest of the application,
- and the other way around: the level of the root logger does not decide what
  skmap reports, an application that sets the root logger to ``ERROR`` still
  sees the ``INFO`` of skmap when it asked skmap for ``INFO``.

The records are still propagated to the root logger, so a plain
``logging.basicConfig()`` is enough to get them printed, skmap only adds a
null handler so that :mod:`logging` does not complain when the application set
no handler up. Nothing else about the format, the handlers or the destination
is decided here, that is the application's.

    import logging
    import skmap

    logging.basicConfig()                       # where the messages go
    skmap.logging.set_level(logging.DEBUG)      # only for skmap

Mirrors ``set_log_verbosity`` of ``sw/lib/cpp/skmap/include/hdlskel/skmap/log.hpp``.
"""

import logging as _logging
from typing import Optional, Union

# Name of the logger every message of the library goes through, the loggers
# written with (get_logger) are children of it.
LOGGER_NAME : str = 'skmap'

# The -v / -vv of the skmap apps (see pip/skmap/src/skmap/cli_utils.py), same
# mapping as LogVerbosity of the c++ library
VERBOSITY_QUIET = 0     # WARNING and above
VERBOSITY_INFO  = 1     # also INFO
VERBOSITY_DEBUG = 2     # also DEBUG

LevelType = Union[int, str]


def child_logger_name(name : Optional[str] = None) -> str:
    """Name of the logger to write with for `name`, a child of :data:`LOGGER_NAME`.

    ``None`` is the skmap logger itself, a name is a child of it. A name that
    already is skmap or one of its children is kept as it is, so a module of
    the library can pass its own ``__name__``.
    """
    if name is None:
        return LOGGER_NAME
    if name == LOGGER_NAME or name.startswith(LOGGER_NAME + '.'):
        return name
    return f'{LOGGER_NAME}.{name}'


class SkmapLog:
    """The logging of the skmap library, one instance: :data:`log`.

    The instance holds the skmap logger and is the one place the verbosity of
    the library is set. Writing messages is normally done with a logger of the
    module that writes them (``log = get_logger(__name__)``), which keeps the
    name of the module in the record, but the singleton writes them too (see
    :meth:`debug` and friends).
    """

    _instance : Optional['SkmapLog'] = None

    def __new__(cls) -> 'SkmapLog':
        inst = SkmapLog._instance
        if inst is None:
            inst = super().__new__(cls)
            logger = _logging.getLogger(LOGGER_NAME)
            # A library does not choose where its messages go, the application
            # does, but logging complains when a logger has no handler at all.
            if not any(getattr(h, '_skmap_null_handler', False) for h in logger.handlers):
                null_handler = _logging.NullHandler()
                null_handler._skmap_null_handler = True #type: ignore
                logger.addHandler(null_handler)
            inst._logger = logger
            SkmapLog._instance = inst
        return inst

    @property
    def logger(self) -> _logging.Logger:
        """The skmap logger itself, for what this class does not wrap (a
        handler, a filter, a formatter, ...)."""
        return self._logger

    def get_logger(self, name : Optional[str] = None) -> _logging.Logger:
        """A logger to write with, a child of the skmap logger (so it takes the
        level set here). `name` is the name of the module writing, ``None`` is
        the skmap logger itself. See :func:`get_logger`."""
        return _logging.getLogger(child_logger_name(name))

    # --- verbosity -------------------------------------------------------

    def set_level(self, level : LevelType) -> None:
        """Level of the whole skmap library, an :mod:`logging` level
        (``logging.INFO``) or its name (``"info"``, ``"INFO"``). Does not change
        the level of any other logger, including the root one."""
        if isinstance(level, str):
            # logging only knows the names written in upper case
            level = level.upper()
        self._logger.setLevel(level)

    def level(self) -> int:
        """The level skmap is writing at (an :mod:`logging` level)."""
        return self._logger.getEffectiveLevel()

    def set_verbosity(self, verbose : int) -> None:
        """Level from the number of ``v`` of a command line (``-v``, ``-vv``),
        the way the skmap apps pick it."""
        if verbose <= VERBOSITY_QUIET:
            self.set_level(_logging.WARNING)
        elif verbose == VERBOSITY_INFO:
            self.set_level(_logging.INFO)
        else:
            self.set_level(_logging.DEBUG)

    def verbosity(self) -> int:
        """The number of ``v`` that gives the level skmap is writing at, more
        than the level asks for is not distinguishable (debug is the last)."""
        level = self.level()
        if level <= _logging.DEBUG:
            return VERBOSITY_DEBUG
        if level <= _logging.INFO:
            return VERBOSITY_INFO
        return VERBOSITY_QUIET

    # --- messages --------------------------------------------------------

    # stacklevel keeps the module and the line of the caller in the record, the
    # frame that called this wrapper, not this file.
    def debug(self, msg : str, *args) -> None:
        self._logger.debug(msg, *args, stacklevel=2)

    def info(self, msg : str, *args) -> None:
        self._logger.info(msg, *args, stacklevel=2)

    def warning(self, msg : str, *args) -> None:
        self._logger.warning(msg, *args, stacklevel=2)

    def error(self, msg : str, *args) -> None:
        self._logger.error(msg, *args, stacklevel=2)

    def critical(self, msg : str, *args) -> None:
        self._logger.critical(msg, *args, stacklevel=2)


# The one instance of the logging of skmap
log = SkmapLog()


# --- the same, as functions, so `skmap.logging.set_level(...)` reads well ---

def get_logger(name : Optional[str] = None) -> _logging.Logger:
    """A logger to write skmap messages with, a child of the skmap logger, so it
    takes the level of :func:`set_level`. `name` is normally the ``__name__`` of
    the module writing, ``None`` gives the skmap logger itself."""
    return log.get_logger(name)

def set_level(level : LevelType) -> None:
    """Level of the skmap library alone, see :meth:`SkmapLog.set_level`."""
    log.set_level(level)

def level() -> int:
    """The level skmap is writing at."""
    return log.level()

def set_verbosity(verbose : int) -> None:
    """Level of skmap from the number of ``v`` of a command line."""
    log.set_verbosity(verbose)

def verbosity() -> int:
    """The number of ``v`` that gives the level skmap is writing at."""
    return log.verbosity()
