from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.apps import apps
from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.core.management import CommandError, call_command
from django.core.management.base import BaseCommand
from django.db import models
from django.db.migrations.state import ProjectState
from django.db.migrations.writer import MigrationWriter
from django.test import SimpleTestCase, TestCase, override_settings

from .management.migrations import StartupMakeMigrations


@override_settings(DEVELOPMENT=True, DEBUG=True)
class RunserverTests(SimpleTestCase):
    def setUp(self):
        self.pending = self.enterContext(patch("shop.management.commands.runserver.migrations_pending"))
        self.commands = self.enterContext(patch("shop.management.commands.runserver.call_command"))
        self.serve = self.enterContext(patch("django.core.management.commands.runserver.run"))

    def start(self):
        call_command("runserver", use_reloader=False, stdout=StringIO(), stderr=StringIO())

    def test_migrates_once_and_preserves_static_files_on_restart(self):
        self.pending.side_effect = [True, False]
        self.start()
        make, migrate = self.commands.call_args_list
        self.assertIsInstance(make.args[0], StartupMakeMigrations)
        self.assertEqual(set(make.args[1:]), {"news", "shop"})
        self.assertIs(make.kwargs["interactive"], False)
        self.assertEqual(migrate.args, ("migrate",))
        self.assertIs(migrate.kwargs["interactive"], False)
        self.assertIsInstance(self.serve.call_args.args[2], StaticFilesHandler)
        self.commands.reset_mock()
        self.start()
        self.commands.assert_called_once()
        self.assertIsInstance(self.commands.call_args.args[0], StartupMakeMigrations)
        self.assertEqual(self.serve.call_count, 2)

    def test_generation_failure_prevents_migration_and_startup(self):
        self.commands.side_effect = CommandError("Xung đột migration")
        with self.assertRaisesMessage(CommandError, "Xung đột migration"):
            self.start()
        self.pending.assert_not_called()
        self.serve.assert_not_called()

    def test_failed_backup_or_migration_prevents_serving(self):
        self.pending.return_value = True
        self.commands.side_effect = [None, CommandError("Sao lưu thất bại")]
        with self.assertRaisesMessage(CommandError, "Sao lưu thất bại"):
            self.start()
        self.serve.assert_not_called()

    @override_settings(DEBUG=False, DEVELOPMENT=False, ALLOWED_HOSTS=["localhost"])
    def test_production_keeps_django_migration_check(self):
        with patch.object(BaseCommand, "check_migrations") as check:
            self.start()
        check.assert_called_once()
        self.commands.assert_not_called()
        self.pending.assert_not_called()


class StartupMakeMigrationsTests(TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(MigrationWriter, "basedir", str(self.directory)))
        self.state = ProjectState.from_apps(apps)
        self.enterContext(patch.object(ProjectState, "from_apps", return_value=self.state))

    def generate(self):
        command = StartupMakeMigrations()
        call_command(command, "news", "shop", interactive=False, verbosity=0, stdout=StringIO())
        return [Path(path) for path in command.written_files]

    def test_writes_only_for_changed_models(self):
        self.assertEqual(self.generate(), [])
        self.state.add_field("shop", "category", "priority", models.IntegerField(default=0), True)
        migration, = self.generate()
        self.assertIn("priority", migration.read_text(encoding="utf-8"))

    def test_does_not_write_migrations_in_dependencies(self):
        with self.assertRaisesMessage(CommandError, "ngoài dự án"):
            StartupMakeMigrations().write_migration_files({"auth": []})
        self.assertFalse(list(self.directory.iterdir()))

    def test_possible_rename_blocks_all_writes(self):
        self.state.add_field("news", "category", "priority", models.IntegerField(default=0), True)
        self.state.rename_field("shop", "category", "description", "summary")
        with self.assertRaisesMessage(CommandError, "python manage.py makemigrations"):
            self.generate()
        self.assertFalse(list(self.directory.iterdir()))

    def test_required_field_without_default_needs_manual_input(self):
        self.state.add_field("news", "category", "priority", models.IntegerField(), True)
        with self.assertRaisesMessage(CommandError, "category.priority"):
            self.generate()
        self.assertFalse(list(self.directory.iterdir()))
