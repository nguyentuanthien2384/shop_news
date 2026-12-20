from django.core.management.commands.migrate import Command as MigrateCommand
from django.db import connections
from django.db.migrations.executor import MigrationExecutor

from shop.management.backups import backup_database


def needs_backup(options):
    if options["prune"]:
        return True
    if options["plan"] or options["check_unapplied"]:
        return False
    # Explicit targets may roll back migrations, even on an up-to-date database.
    if options["app_label"] or options["run_syncdb"]:
        return True
    # The Windows and Docker launchers call migrate on every startup.
    executor = MigrationExecutor(connections[options["database"]])
    return bool(executor.migration_plan(executor.loader.graph.leaf_nodes()))


class Command(MigrateCommand):
    def handle(self, *args, **options):
        if needs_backup(options):
            backup_database(options["database"], "before-migrate", self.stdout, options["verbosity"])
        return super().handle(*args, **options)
