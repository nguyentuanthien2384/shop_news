from django.core.management.commands.loaddata import Command as LoadDataCommand

from shop.management.backups import backup_database


class Command(LoadDataCommand):
    def handle(self, *fixture_labels, **options):
        # Includes init_demo, which calls loaddata only after checking the tables.
        backup_database(options["database"], "before-loaddata", self.stdout, options["verbosity"])
        return super().handle(*fixture_labels, **options)
