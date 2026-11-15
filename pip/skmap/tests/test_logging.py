"""Tests for the logging of the skmap library (`skmap.logging`).

skmap logs through a logger of its own (`skmap`), not through the root logger,
so an application sets the verbosity of the library without setting the
verbosity of everything else, and the other way around.

Run with: python3 -m pytest pip/skmap/tests -q
"""

import logging
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _path in (ROOT / 'pip' / 'skmap' / 'src', ROOT / 'pip' / 'regio' / 'src'):
    sys.path.insert(0, str(_path))

import skmap                            # noqa: E402, F401  (binds skmap.logging)
from skmap import logging as skmap_logging  # noqa: E402


class RecordHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records : list[logging.LogRecord] = []
    def emit(self, record : logging.LogRecord):
        self.records.append(record)


@pytest.fixture
def skmap_records():
    """Every record skmap writes, the level of the library put back afterwards"""
    handler = RecordHandler()
    logger = skmap_logging.log.logger
    level_before = logger.level     # the level set here, NOTSET (0) included
    logger.addHandler(handler)
    yield handler.records
    logger.removeHandler(handler)
    logger.setLevel(level_before)


# --- the library has a logger of its own -------------------------------------

def test_the_logger_of_the_library_is_skmap():
    assert skmap_logging.log.logger.name == skmap_logging.LOGGER_NAME == 'skmap'

def test_a_module_of_skmap_logs_under_skmap():
    from skmap.module import log as module_log
    from skmap.code_generator_all_hpp import log as all_hpp_log
    assert module_log.name == 'skmap.module'
    assert all_hpp_log.name == 'skmap.code_generator_all_hpp'

def test_importing_skmap_does_not_configure_the_application():
    """no handler, no level on the root logger, no basicConfig: the application
    decides where its messages go"""
    out = subprocess.run(
        [sys.executable, '-c',
         'import logging, skmap;'
         'assert logging.root.handlers == [], logging.root.handlers;'
         'assert logging.root.level == logging.WARNING, logging.root.level;'
         'assert logging.getLogger("skmap").level == logging.NOTSET;'
         'print("clean")'],
        env = {'PYTHONPATH' : str(ROOT / 'pip' / 'skmap' / 'src') + ':' + str(ROOT / 'pip' / 'regio' / 'src'),
               'PATH' : '/usr/bin:/bin'},
        capture_output = True, text = True)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == 'clean'

def test_the_library_logs_in_a_null_handler_only():
    """skmap does not print by itself, the handlers of the application do"""
    handlers = skmap_logging.log.logger.handlers
    assert len(handlers) == 1
    assert isinstance(handlers[0], logging.NullHandler)


# --- one instance ------------------------------------------------------------

def test_the_singleton_is_the_same_object():
    assert skmap_logging.SkmapLog() is skmap_logging.log
    assert skmap_logging.SkmapLog().logger is skmap_logging.log.logger
    # making it again does not add a handler
    assert len(skmap_logging.log.logger.handlers) == 1

def test_get_logger_gives_a_child_of_skmap():
    assert skmap_logging.get_logger().name == 'skmap'
    assert skmap_logging.get_logger('module').name == 'skmap.module'
    # a name already under skmap is kept (a module of the library passes __name__)
    assert skmap_logging.get_logger('skmap.module').name == 'skmap.module'
    # any other name is put under skmap, it does not log in the middle of the
    # names of the application
    assert skmap_logging.get_logger(__name__).name == f'skmap.{__name__}'
    assert skmap_logging.get_logger('module').getEffectiveLevel() \
        == skmap_logging.log.logger.getEffectiveLevel()


# --- the level of skmap alone ------------------------------------------------

def test_set_level_leaves_the_root_logger_alone(skmap_records):
    level_root_before = logging.root.level
    skmap_logging.set_level(logging.DEBUG)
    assert skmap_logging.level() == logging.DEBUG
    assert logging.root.level == level_root_before

def test_set_level_takes_a_name(skmap_records):
    skmap_logging.set_level('debug')
    assert skmap_logging.level() == logging.DEBUG
    skmap_logging.set_level('INFO')
    assert skmap_logging.level() == logging.INFO
    with pytest.raises(ValueError):
        skmap_logging.set_level('chatty')

def test_set_verbosity_is_the_v_of_the_command_line(skmap_records):
    for verbose, expected in [(0, logging.WARNING), (-1, logging.WARNING),
                              (1, logging.INFO), (2, logging.DEBUG), (9, logging.DEBUG)]:
        skmap_logging.set_verbosity(verbose)
        assert skmap_logging.level() == expected
        # debug is the last level, more v than that is not distinguishable
        expected_v = 0 if verbose <= 0 else min(verbose, skmap_logging.VERBOSITY_DEBUG)
        assert skmap_logging.verbosity() == expected_v

def test_a_child_takes_the_level_of_the_library(skmap_records):
    module_log = skmap_logging.get_logger('module')
    skmap_logging.set_level(logging.ERROR)
    module_log.warning('not a record')
    assert skmap_records == []
    skmap_logging.set_level(logging.DEBUG)
    module_log.warning('a record')
    assert [r.getMessage() for r in skmap_records] == ['a record']

def test_the_level_of_skmap_does_not_follow_the_root(skmap_records, caplog):
    """the handlers of the application get the records of skmap (they are
    propagated), the level of the root logger does not decide what skmap says"""
    root_level_before = logging.root.level
    logging.root.setLevel(logging.CRITICAL)      # the application is quiet
    try:
        skmap_logging.set_level(logging.INFO)
        skmap_logging.log.info('an info of skmap')
    finally:
        logging.root.setLevel(root_level_before)
    assert 'an info of skmap' in [r.getMessage() for r in skmap_records]
    assert 'an info of skmap' in caplog.text


# --- the messages ------------------------------------------------------------

def test_the_singleton_writes_and_keeps_the_caller(skmap_records):
    skmap_logging.log.warning('a %s of %s', 'message', 'the singleton')
    record, = skmap_records
    assert record.name == 'skmap'
    assert record.levelno == logging.WARNING
    assert record.getMessage() == 'a message of the singleton'
    # the module / line in the record is the caller of the wrapper, not
    # skmap/logging.py (stacklevel of the wrappers)
    assert record.pathname == __file__

def test_the_library_does_not_log_through_the_root(skmap_records):
    """a message of skmap is not a message of the root logger"""
    from skmap.module import log as module_log
    module_log.error('an error of a module')
    assert [r.name for r in skmap_records] == ['skmap.module']
