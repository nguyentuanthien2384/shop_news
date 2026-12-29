"""Snapshots for the configured database, shared by the Django commands."""

import os
import shutil
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

from django.conf import settings
from django.core.management import CommandError
from django.db import connections
from django.utils import timezone


def _check_lock(status, remaining, total):
    # The sqlite3 backup API would otherwise retry a locked source indefinitely.
    if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        raise sqlite3.OperationalError("SQLite đang bị khóa, hãy thử lại sau.")


def _copy_sqlite(source, destination):
    # Read the committed database including WAL, even inside init_demo's transaction.
    uri = source.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as reader, closing(
        sqlite3.connect(destination)
    ) as writer:
        reader.backup(writer, progress=_check_lock)
        writer.execute("PRAGMA journal_mode=DELETE")
        if writer.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise CommandError("Bản sao SQLite không vượt qua kiểm tra toàn vẹn.")


def _dump_mysql(connection, destination):
    program = "mariadb-dump" if connection.mysql_is_mariadb else "mysqldump"
    binary = shutil.which(program)
    if not binary and program == "mysqldump":
        binary = shutil.which("mariadb-dump")
    if not binary:
        raise CommandError(f"Cần cài {program} và thêm vào PATH để sao lưu.")

    # Django supplies connection options and keeps the password out of argv.
    args, extra_env = connection.client.settings_to_cmd_args_env(connection.settings_dict, [])
    flags = ["--no-defaults", "--single-transaction", "--quick", "--no-tablespaces"]
    # Debian có thể cung cấp mysqldump qua liên kết tới mariadb-dump.
    if not connection.mysql_is_mariadb and Path(binary).resolve().stem != "mariadb-dump":
        flags.append("--set-gtid-purged=OFF")
    env = os.environ.copy()
    env.pop("MYSQL_PWD", None)
    with destination.open("wb") as output:
        subprocess.run(
            [binary, *flags, *args[1:]], env={**env, **(extra_env or {})},
            stdout=output, check=True,
        )
    if not destination.stat().st_size:
        raise CommandError(f"{program} trả về tệp trống.")


def _snapshot(connection, label):
    if connection.vendor == "sqlite":
        name = connection.settings_dict["NAME"]
        if connection.creation.is_in_memory_db(name):
            return None
        source = Path(name)
        try:
            if not source.stat().st_size:
                return None
        except FileNotFoundError:
            return None
        directory = source.parent / "backups"
        suffix = ".sqlite3"
    elif connection.vendor == "mysql":
        if not connection.introspection.table_names():
            return None
        directory = settings.DATA_DIR / "backups"
        suffix = ".sql"
    else:
        raise CommandError(f"Chưa hỗ trợ sao lưu {connection.vendor}.")

    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    timestamp = timezone.localtime().strftime("%Y%m%d-%H%M%S")
    prefix = f"{label}-{timestamp}-"
    with NamedTemporaryFile(dir=directory, prefix=prefix, suffix=".partial", delete=False) as tmp:
        partial = Path(tmp.name)
    try:
        if connection.vendor == "sqlite":
            _copy_sqlite(source, partial)
        else:
            _dump_mysql(connection, partial)
        with partial.open("rb+") as handle:
            os.fsync(handle.fileno())
        return partial.rename(partial.with_suffix(suffix))
    finally:
        partial.unlink(missing_ok=True)


def backup_database(alias, label, stdout, verbosity):
    try:
        path = _snapshot(connections[alias], label)
    except (OSError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        raise CommandError(f"Sao lưu thất bại, đã dừng thao tác ({alias}). {exc}") from exc
    if path and verbosity:
        stdout.write(f"Đã sao lưu cơ sở dữ liệu vào {path}")
    return path
