from issabel import ami, BaseEndpoint, Extension, ConfigException

import threading

Extension = Extension.Extension
ConfigException = ConfigException.ConfigException


class ThreadConnectionPool(object):
    '''Database "pool" with one connection per thread (replaces eventlet.db_pool).

    get() returns the calling thread's connection, opening it on first use
    with connect(); put() keeps it for the thread, so the get()/put() pairs
    of BaseEndpoint and the vendor classes keep working unchanged. MySQLdb
    connections must not be shared between threads, which this guarantees.
    close() closes every connection opened through the pool.
    '''
    def __init__(self, connect):
        self._connect = connect
        self._local = threading.local()
        self._all = []
        self._lock = threading.Lock()

    def get(self):
        conn = getattr(self._local, 'conn', None)
        if conn is None:
            conn = self._connect()
            self._local.conn = conn
            with self._lock:
                self._all.append(conn)
        return conn

    def put(self, conn):
        pass

    def close(self):
        with self._lock:
            conns, self._all = self._all, []
        for conn in conns:
            try:
                conn.close()
            except Exception:
                pass
        self._local = threading.local()
