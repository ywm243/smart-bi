import oracledb
from contextlib import contextmanager
from .config import DBConfig

IC_DIR = "/home/ywm/oracle/instantclient_21_12"
try:
    oracledb.init_oracle_client(lib_dir=IC_DIR)
except oracledb.Error as e:
    raise RuntimeError(
        f"Oracle Instant Client 初始化失败: {e}\n"
        f"请用 run.sh 启动:  export LD_LIBRARY_PATH={IC_DIR}:\$LD_LIBRARY_PATH"
    ) from e

_config = DBConfig()


@contextmanager
def get_db():
    conn = oracledb.connect(user=_config.user, password=_config.password, dsn=_config.dsn)
    try:
        yield conn
    finally:
        conn.close()
