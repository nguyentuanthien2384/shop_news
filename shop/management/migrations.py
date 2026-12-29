from django.core.management import CommandError
from django.core.management.commands.makemigrations import Command as MakeMigrationsCommand
from django.db import DEFAULT_DB_ALIAS, connections, migrations
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.questioner import MigrationQuestioner

PROJECT_APPS = ("news", "shop")


class StartupQuestioner(MigrationQuestioner):
    """Không tự chọn giá trị cho các bản ghi hiện có khi runserver tải lại."""

    def ask_not_null_addition(self, field_name, model_name):
        raise CommandError(
            f"Cần quyết định cách điền dữ liệu cho {model_name}.{field_name}. "
            "Hãy chạy 'python manage.py makemigrations' rồi khởi động lại máy chủ."
        )

    ask_not_null_alteration = ask_not_null_addition
    ask_auto_now_add_addition = ask_not_null_addition
    ask_unique_callable_default_addition = ask_not_null_addition


class StartupMakeMigrations(MakeMigrationsCommand):
    """Dùng riêng cho runserver. Lệnh makemigrations thủ công vẫn giữ nguyên."""

    def autodetector(self, from_state, to_state, questioner):
        return super().autodetector(
            from_state, to_state, StartupQuestioner(specified_apps=questioner.specified_apps)
        )

    def write_migration_files(self, changes, update_previous_migration_paths=None):
        # Django có thể hiểu đổi tên là xóa rồi tạo lại khi chạy không tương tác.
        # Kiểm tra toàn bộ thay đổi trước khi ghi bất kỳ tệp nào.
        for app, planned in changes.items():
            if app not in PROJECT_APPS:
                raise CommandError(f"Cần kiểm tra migration phụ thuộc của ứng dụng ngoài dự án '{app}'.")
            for migration in planned:
                for operation in migration.operations:
                    if isinstance(operation, (migrations.RemoveField, migrations.DeleteModel)):
                        raise CommandError(
                            f"Phát hiện thao tác có thể xóa dữ liệu ở {app}: {operation.describe()}. "
                            "Hãy chạy 'python manage.py makemigrations' để xác nhận thay đổi hoặc đổi tên."
                        )
        self.verbosity = 1
        super().write_migration_files(changes, update_previous_migration_paths)


def migrations_pending(database=DEFAULT_DB_ALIAS, *, app=None):
    executor = MigrationExecutor(connections[database])
    return bool(executor.migration_plan(executor.loader.graph.leaf_nodes(app)))
