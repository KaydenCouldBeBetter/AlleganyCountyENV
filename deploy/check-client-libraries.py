"""Fail the image build if psycopg can use the old bundled client libraries."""
import ctypes
import ctypes.util

import psycopg

assert psycopg.pq.__impl__ == 'python', 'psycopg must use the system-linked implementation'
# Debian 13 supplies PostgreSQL 17's supported client library; 17.12 contains
# the November security fixes (18.7 is the corresponding server release).
pq_version = psycopg.pq.version()
assert 170012 <= pq_version < 180000 or 180007 <= pq_version < 190000, (
    f'Unqualified libpq release: {pq_version}'
)
libssl = ctypes.CDLL(ctypes.util.find_library('ssl'))
libssl.OpenSSL_version.restype = ctypes.c_char_p
version = libssl.OpenSSL_version(0).decode()
assert version.startswith('OpenSSL 3.5.10 '), version
print(f'psycopg={psycopg.pq.__impl__}; libpq={psycopg.pq.version()}; {version}')
