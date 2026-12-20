import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.conf import settings
from django.core.management import CommandError
from django.db.backends.mysql.client import DatabaseClient
from django.test import SimpleTestCase

from shop.management.backups import _dump_mysql


class SQLiteBackupTests(SimpleTestCase):
    """Exercise the real CLI against a disposable, file-backed database."""

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix="shopnews-backup-")))
        self.database = self.root / "db.sqlite3"
        self.backups = self.root / "backups"

    def manage(self, *args, fails=False):
        env = {
            **os.environ,
            "DJANGO_DATA_DIR": str(self.root),
            "DJANGO_SETTINGS_MODULE": "mysite.settings_development",
            "DJANGO_DEBUG_TOOLBAR": "0",
            "MAIL_MODE": "console",
            "DB_ENGINE": "sqlite",
            "PYTHONUTF8": "1",
        }
        result = subprocess.run(
            [sys.executable, str(settings.BASE_DIR / "manage.py"), *args],
            cwd=self.root, env=env, capture_output=True, encoding="utf-8", timeout=60,
        )
        if fails:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Sao lưu thất bại", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)

    def scalar(self, path, sql):
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            return db.execute(sql).fetchone()[0]

    def test_pre_migration_and_fixture_snapshots(self):
        self.manage("migrate", "--noinput")
        self.assertTrue(self.database.is_file())
        self.assertFalse(list(self.backups.glob("*.sqlite3")))
        self.manage("init_demo")
        initial, = self.backups.glob("before-loaddata-*.sqlite3")
        count = "SELECT count(*) FROM shop_product"
        self.assertEqual(self.scalar(initial, count), 0)
        self.assertEqual(self.scalar(self.database, count), 58)

        self.manage("migrate", "--noinput")
        self.manage("init_demo")
        self.manage("migrate", "shop", "0008", "--plan")
        self.assertEqual(list(self.backups.iterdir()), [initial])

        self.manage("migrate", "shop", "0008", "--noinput")
        previous, = self.backups.glob("before-migrate-*.sqlite3")
        index = "SELECT count(*) FROM sqlite_master WHERE name='shop_product_price_idx'"
        self.assertEqual(self.scalar(previous, index), 1)
        self.assertEqual(self.scalar(self.database, index), 0)
        self.manage("migrate", "--noinput")
        forward, = set(self.backups.glob("before-migrate-*.sqlite3")) - {previous}
        self.assertEqual(self.scalar(forward, index), 0)
        self.assertEqual(self.scalar(self.database, index), 1)

        # Leave the most recent committed edit in the WAL while loaddata runs.
        with closing(sqlite3.connect(self.database)) as editor:
            editor.execute("PRAGMA journal_mode=WAL")
            editor.execute("UPDATE shop_product SET name='Private edit' WHERE id=22")
            editor.commit()
            self.manage("loaddata", "demo")
            saved, = set(self.backups.glob("before-loaddata-*.sqlite3")) - {initial}
            name = "SELECT name FROM shop_product WHERE id=22"
            self.assertEqual(self.scalar(saved, name), "Private edit")
            self.assertEqual(self.scalar(self.database, name), "Cây Vạn Lộc")
        self.assertFalse(list(self.backups.glob("*.partial*")))

    def test_backup_failure_blocks_both_commands(self):
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("CREATE TABLE keep_me (id INTEGER PRIMARY KEY)")
        self.backups.write_text("Not a directory", encoding="utf-8")
        before = self.database.read_bytes()
        self.manage("migrate", "--noinput", fails=True)
        self.manage("loaddata", "demo", fails=True)
        self.assertEqual(self.database.read_bytes(), before)

    def test_unreadable_source_does_not_leave_partial_backup(self):
        self.database.write_bytes(b"not a SQLite database")
        self.manage("backup_db", fails=True)
        self.assertEqual(list(self.backups.iterdir()), [])


class MySQLBackupTests(SimpleTestCase):
    @patch("shop.management.backups.shutil.which", side_effect=lambda name: name)
    @patch("shop.management.backups.subprocess.run")
    def test_dump_arguments_and_empty_output(self, run, which):
        db = Mock(client=DatabaseClient)
        db.settings_dict = {
            "NAME": "sample", "HOST": "127.0.0.1", "PORT": "3307",
            "USER": "demo", "PASSWORD": "sample-password", "OPTIONS": {},
        }
        with TemporaryDirectory() as root:
            for maria, tool in [(True, "mariadb-dump"), (False, "mysqldump")]:
                db.mysql_is_mariadb = maria
                with self.assertRaisesMessage(CommandError, "tệp trống"):
                    _dump_mysql(db, Path(root) / "dump")
                args = run.call_args.args[0]
                self.assertEqual(args[0], tool)
                self.assertIn("--single-transaction", args)
                self.assertIn("--port=3307", args)
                self.assertEqual(args[-1], "sample")
                self.assertNotIn("sample-password", " ".join(args))
                self.assertTrue(run.call_args.kwargs["check"])
