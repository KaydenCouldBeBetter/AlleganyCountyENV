"""PostgreSQL-backed fixed-window counters alongside Django's shared mail cache."""
import base64
import pickle

from django.core.cache.backends.db import DatabaseCache
from django.db import connections, router, transaction


class AccountDatabaseCache(DatabaseCache):
    def increment_window(self, key, seconds):
        alias = router.db_for_write(self.cache_model_class)
        connection = connections[alias]
        stored_key = self.make_and_validate_key(key)
        table = connection.ops.quote_name(self._table)
        with transaction.atomic(using=alias), connection.cursor() as cursor:
            # Serialize first creation as well as increments across web connections.
            cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', [stored_key])
            count = self.get(key)
            if count is None:
                self.set(key, 1, timeout=seconds)
                return 1
            count += 1
            value = base64.b64encode(pickle.dumps(count, self.pickle_protocol)).decode('ascii')
            # Keep the original expiry exactly; DatabaseCache.incr resets it.
            cursor.execute(f'UPDATE {table} SET value = %s WHERE cache_key = %s', [value, stored_key])
            return count

    def _cull(self, db, cursor, now, num):
        # Active limits must not disappear when unrelated cache keys fill the table.
        table = connections[db].ops.quote_name(self._table)
        cursor.execute(f'DELETE FROM {table} WHERE expires < %s', [now])
