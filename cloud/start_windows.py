"""在 Windows 上启动本机联调服务，复用与 Docker 版本相同的 SQL 和应用。"""

import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

import pymysql

CLOUD = Path(__file__).resolve().parent
API_PORT = 8080
MQTT_PORT = 1883
HOST = "127.0.0.1"
DATABASE = "factory_monitor"
USERNAME = "factory"


def settings_for(runtime):
    """首次生成本机联调密钥，重启沿用保存值以访问已有数据库。"""
    path = runtime / "local-settings.json"
    if not path.exists():
        data = {"mysql_port": 13306}
        for key in ("mysql_password", "mysql_root_password", "mqtt_password"):
            data[key] = secrets.token_hex(24)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


def locate(program, explicit, directory):
    """优先使用指定的程序文件，其次查找用户目录中的便携版。"""
    if explicit:
        path = Path(explicit).resolve()
        if path.is_file():
            return path
        raise RuntimeError(f"找不到 {path}")
    path = next(directory.rglob(program), None)
    if path is None:
        raise RuntimeError(f"找不到 {program}，请指定便携版程序路径")
    return path


def listening(port):
    try:
        with socket.create_connection((HOST, port), timeout=0.5):
            return True
    except OSError:
        return False


def await_ready(check, description, timeout=20):
    deadline = time.monotonic() + timeout
    while not check():
        if time.monotonic() >= deadline:
            raise RuntimeError(f"{description} 未就绪")
        time.sleep(0.3)


def spawn(command, runtime, name, env):
    """后台进程输出统一写日志，启动器返回后服务继续提供访问。"""
    with (runtime / f"{name}.log").open("ab") as log:
        return subprocess.Popen(
            command, cwd=CLOUD, env=env, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        )


def database_connection(settings, user, password):
    return pymysql.connect(
        host=HOST, port=settings["mysql_port"], user=user, password=password,
        autocommit=True, charset="utf8mb4", connect_timeout=3,
    )


def database_ready(settings):
    try:
        db = database_connection(settings, USERNAME, settings["mysql_password"])
        with db, db.cursor() as cursor:
            cursor.execute("SELECT id FROM factory_monitor.device_events LIMIT 0")
        return True
    except pymysql.MySQLError:
        return False


def bootstrap_database(settings):
    """用管理员执行建库脚本，应用账号仅保留查询和入库权限。"""
    try:
        db = database_connection(settings, "root", settings["mysql_root_password"])
    except pymysql.err.OperationalError as error:
        if error.args[0] != 1045:
            raise
        db = database_connection(settings, "root", "")

    with db, db.cursor() as cursor:
        cursor.execute("ALTER USER 'root'@'localhost' IDENTIFIED BY %s", (settings["mysql_root_password"],))
        cursor.execute("CREATE DATABASE IF NOT EXISTS factory_monitor CHARACTER SET utf8mb4")
        cursor.execute("CREATE USER IF NOT EXISTS 'factory'@'localhost' IDENTIFIED BY %s",
                       (settings["mysql_password"],))
        cursor.execute("GRANT SELECT, INSERT ON factory_monitor.* TO 'factory'@'localhost'")
        schema = (CLOUD / "sql/01-schema.sql").read_text(encoding="utf-8")
        for sql in schema.split(";"):
            if sql.strip():
                cursor.execute(sql)


def start_database(executable, runtime, settings, env):
    """使用项目私有数据目录及 13306 端口，避免影响本机其他 MySQL 工程。"""
    if database_ready(settings):
        return
    if listening(settings["mysql_port"]):
        raise RuntimeError("MySQL 端口已被占用，且项目库未通过连接校验")

    data = runtime / "mysql-data"
    data.mkdir(exist_ok=True)
    base = executable.parent.parent
    mysql = [str(executable), "--no-defaults", "--console", f"--basedir={base}", f"--datadir={data}"]
    if not (data / "mysql.ibd").exists():
        with (runtime / "mysql-init.log").open("ab") as log:
            subprocess.run(mysql + ["--initialize-insecure"], stdout=log, stderr=subprocess.STDOUT, check=True)
    db = spawn(mysql + [f"--bind-address={HOST}", f"--port={settings['mysql_port']}", "--mysqlx=OFF"],
               runtime, "mysql", env)
    try:
        await_ready(lambda: listening(settings["mysql_port"]), "MySQL")
        if not database_ready(settings):
            bootstrap_database(settings)
    except BaseException:
        if db.poll() is None:
            db.terminate()
        raise


def start_broker(executable, runtime, settings, env):
    """本机 broker 需要账号和密码，固定绑定回环地址。"""
    if listening(MQTT_PORT):
        return
    config = runtime / "mosquitto.conf"
    password = runtime / "mosquitto.passwd"
    data = runtime / "mqtt-data"
    data.mkdir(exist_ok=True)
    if not password.exists():
        tool = executable.with_name("mosquitto_passwd.exe")
        subprocess.run([str(tool), "-b", "-c", str(password), USERNAME, settings["mqtt_password"]],
                       stdout=subprocess.DEVNULL, check=True)
    config.write_text(
        f"listener {MQTT_PORT} {HOST}\nallow_anonymous false\n"
        f"password_file {password.as_posix()}\npersistence true\n"
        f"persistence_location {data.as_posix()}/\n",
        encoding="utf-8",
    )
    spawn([str(executable), "-c", str(config)], runtime, "mqtt", env)
    await_ready(lambda: listening(MQTT_PORT), "MQTT")


def ingest_worker(runtime):
    """持有本机互斥锁，重复执行启动器时沿用现有入库进程。"""
    import msvcrt

    from ingest import main

    with (runtime / "ingest.lock").open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"\0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return
        main()


def api_ready():
    try:
        with urlopen(f"http://{HOST}:{API_PORT}/health", timeout=2) as response:
            return json.load(response) == {"status": "ok"}
    except (OSError, ValueError):
        return False


def start(args):
    runtime = Path(os.environ["LOCALAPPDATA"]) / "FactoryMonitorRuntime"
    runtime.mkdir(exist_ok=True)
    if args.ingest_worker:
        ingest_worker(runtime)
        return

    settings = settings_for(runtime)
    mysql = locate("mysqld.exe", args.mysqld, runtime / "mysql")
    broker = locate("mosquitto.exe", args.mosquitto, runtime / "mosquitto-native")
    env = {
        **os.environ,
        "MYSQL_HOST": HOST, "MYSQL_PORT": str(settings["mysql_port"]),
        "MYSQL_DATABASE": DATABASE, "MYSQL_USER": USERNAME, "MYSQL_PASSWORD": settings["mysql_password"],
        "MQTT_HOST": HOST, "MQTT_PORT": str(MQTT_PORT),
        "MQTT_USERNAME": USERNAME, "MQTT_PASSWORD": settings["mqtt_password"],
        "FACTORY_SIM_RUNTIME": str(runtime),
        "PYTHONUNBUFFERED": "1",
    }

    start_database(mysql, runtime, settings, env)
    start_broker(broker, runtime, settings, env)
    spawn([sys.executable, str(Path(__file__).resolve()), "--ingest-worker"], runtime, "ingest", env)
    if not listening(API_PORT):
        spawn([sys.executable, "-m", "uvicorn", "api:app", "--host", HOST, "--port", str(API_PORT)],
              runtime, "api", env)
    await_ready(api_ready, "上位机 API")
    print(f"上位机 http://{HOST}:{API_PORT}/")
    print(f"本机 MQTT {HOST}:{MQTT_PORT}，启动日志位于 {runtime}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mysqld", help="MySQL 8.4 便携版 mysqld.exe 路径")
    parser.add_argument("--mosquitto", help="Mosquitto 2 便携版 mosquitto.exe 路径")
    parser.add_argument("--ingest-worker", action="store_true", help=argparse.SUPPRESS)
    if sys.platform != "win32":
        parser.error("本机启动器适用于 Windows")
    try:
        start(parser.parse_args())
    except (OSError, RuntimeError, pymysql.MySQLError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"启动失败：{error}\n")
