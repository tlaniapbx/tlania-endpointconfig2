from tlania import ami, BaseEndpoint, Extension, ConfigException

import threading

Extension = Extension.Extension
ConfigException = ConfigException.ConfigException


class ThreadConnectionPool(object):
    '''"Pool" de base de datos con una conexión por hilo (reemplaza a eventlet.db_pool).

    get() devuelve la conexión del hilo que llama, abriéndola en el primer uso
    con connect(); put() la conserva para el hilo, de modo que los pares get()/put()
    de BaseEndpoint y de las clases de fabricantes siguen funcionando sin cambios. Las conexiones
    de MySQLdb no deben compartirse entre hilos, lo cual esto garantiza.
    close() cierra todas las conexiones abiertas mediante el pool.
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
