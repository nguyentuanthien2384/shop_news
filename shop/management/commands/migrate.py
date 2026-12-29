from django.core.management.commands.migrate import Command as MigrateCommand

from shop.management.backups import backup_database
from shop.management.migrations import migrations_pending


def needs_backup(options):
    if options["prune"]:
        return True
    if options["plan"] or options["check_unapplied"]:
        return False
    # Explicit targets may roll back migrations, even on an up-to-date database.
    if options["app_label"] or options["run_syncdb"]:
        return True
    # The Windows and Docker launchers call migrate on every startup.
    return migrations_pending(options["database"])


class Command(MigrateCommand):
    def handle(self, *args, **options):
        if needs_backup(options):
            backup_database(options["database"], "before-migrate", self.stdout, options["verbosity"])
        return super().handle(*args, **options)
