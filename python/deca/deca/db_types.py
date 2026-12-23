import functools
import sqlite3
import re
import time
from deca.util import make_dir_for_file, DecaSignal
from deca.hashes import hash32_func, hash_all_func

# COTWed DECA: a statement is retried while another program holds the database lock; after this many seconds it
# stops waiting and raises.
DB_LOCKED_TIMEOUT = 5 * 60


node_flag_compression_type_mask = 0xFF
node_flag_compression_type_shift = 0
node_flag_compression_flag_mask = 0xFF00
node_flag_compression_flag_shift = 8
node_flag_v_hash_type_mask = 0x3 << 16
node_flag_v_hash_type_4 = 0x1 << 16
node_flag_v_hash_type_6 = 0x2 << 16
node_flag_v_hash_type_8 = 0x3 << 16

node_flag_temporary_file = 1 << 20
node_flag_processed_file_raw_no_name = 1 << 21
node_flag_processed_file_raw_with_name = 1 << 22
node_flag_processed_file_type = 1 << 23
node_flag_processed_file_specific = 1 << 24
# COTWed DECA: a processing step raised an exception on this node; it is not retried during the scan (anomaly A2)
node_flag_processing_failed = 1 << 25


def to_bytes(s):
    if isinstance(s, str):
        s = s.encode('ascii', 'ignore')
    return s


def to_str(s):
    if isinstance(s, bytes):
        s = s.decode('utf-8')
    return s


def make_hash_string_tuple(string):
    string = to_bytes(string)

    period_pos = string.rfind(b'.')

    if period_pos >= 0:
        ext_string = string[period_pos:]
    else:
        ext_string = b''

    ext_hash32 = hash32_func(ext_string)
    hash32, hash48, hash64 = hash_all_func(string)

    return string, hash32, hash48, hash64, ext_hash32


@functools.lru_cache(maxsize=128)
def _regex_pair(expr):
    """
    Text and bytes forms of one regular expression, compiled once.

    SQLite calls the REGEXP functions once per row: compiling inside the call (as before) dominated the cost of a
    filter. Both forms are needed because v_path is stored as TEXT by the scan but as BLOB by other writers, and the
    old implementation encoded everything to ASCII, which raised on any non-ASCII path or filter.
    """
    text = expr.decode('utf-8') if isinstance(expr, (bytes, bytearray)) else expr
    return re.compile(text), re.compile(text.encode('utf-8'))


def _regex_for(expr, item):
    text_re, bytes_re = _regex_pair(expr)
    return bytes_re if isinstance(item, (bytes, bytearray)) else text_re


def regexp(expr, item):
    """SQLite REGEXP operator (``item REGEXP expr``): true if expr is found anywhere in item (re.search)."""
    if item is None or expr is None:
        return False
    return _regex_for(expr, item).search(item) is not None


def regexp_match(expr, item):
    """SQLite REGEXP_MATCH(expr, item): true if expr matches at the start of item (re.match), like VfsView masks."""
    if item is None or expr is None:
        return False
    return _regex_for(expr, item).match(item) is not None


class DbBase:
    def __init__(self, db_filename, logger):
        self.logger = logger

        self.db_changed_signal = DecaSignal()

        # setup data base
        self.db_filename = db_filename
        make_dir_for_file(self.db_filename)

        # check_same_thread=False: the GUI opens and scans a project in a worker thread, then hands the whole object
        # to the GUI thread. The connection is never used by two threads at the same time (the worker is finished
        # before the hand-off), which is the condition sqlite3 requires when the same-thread check is disabled.
        self.db_conn = sqlite3.connect(self.db_filename, check_same_thread=False)
        # self.db_conn.text_factory = bytes
        self.db_conn.create_function("REGEXP", 2, regexp, deterministic=True)
        self.db_conn.create_function("REGEXP_MATCH", 2, regexp_match, deterministic=True)
        self.db_cur = self.db_conn.cursor()

    def logger_set(self, logger):
        self.logger = logger

    def handle_exception(self, dbg, exc: sqlite3.OperationalError, start: float):
        """Called in an except block. Returns to retry (database locked, for less than DB_LOCKED_TIMEOUT since
        start, a time.monotonic value), else raises."""
        if len(exc.args) == 1 and exc.args[0] == 'database is locked':
            waited = time.monotonic() - start
            if waited >= DB_LOCKED_TIMEOUT:
                raise sqlite3.OperationalError(
                    '{}: database still locked after {:.0f} s: {}. Another program is using this project: close it '
                    'and retry.'.format(dbg, waited, self.db_filename)) from exc
            self.logger.log(f'{dbg}: Waiting on database...')
        else:
            print(dbg, exc, exc.args)
            raise

    def db_execute_one(self, stmt, params=None, dbg='db_execute_one'):
        if params is None:
            params = []

        start = time.monotonic()
        while True:
            try:
                result = self.db_cur.execute(stmt, params)
                break
            except sqlite3.OperationalError as exc:
                self.handle_exception(dbg, exc, start)

        return result

    def db_execute_many(self, stmt, params=None, dbg='db_execute_many'):
        if params is None:
            params = []

        start = time.monotonic()
        while True:
            try:
                result = self.db_cur.executemany(stmt, params)
                break
            except sqlite3.OperationalError as exc:
                self.handle_exception(dbg, exc, start)

        return result

    def db_query_one(self, stmt, params=None, dbg='db_query_one'):
        if params is None:
            params = []

        start = time.monotonic()
        while True:
            try:
                result = self.db_cur.execute(stmt, params)
                result = result.fetchone()
                break
            except sqlite3.OperationalError as exc:
                self.handle_exception(dbg, exc, start)

        return result

    def db_query_all(self, stmt, params=None, dbg='db_query_all'):
        if params is None:
            params = []

        start = time.monotonic()
        while True:
            try:
                result = self.db_cur.execute(stmt, params)
                result = result.fetchall()
                break
            except sqlite3.OperationalError as exc:
                self.handle_exception(dbg, exc, start)

        return result
