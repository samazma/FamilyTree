"""Take a verified, standalone SQLite backup of the local editor."""
import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone


def backup_database(source, directory):
    source = source.resolve(strict=True)
    if not source.is_file() or source.stat().st_size == 0:
        raise CommandError(f"قاعدة SQLite غير متاحة أو فارغة في {source}")
    directory = directory.expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M%S")
    # Stage on the destination volume, including when it is a removable drive.
    with TemporaryDirectory(prefix=f"family-{stamp}-", dir=directory) as staging:
        pending = Path(staging) / "copy.sqlite3"
        target = directory / f"{Path(staging).name}.sqlite3"
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
            with closing(sqlite3.connect(pending)) as copy:
                original.backup(copy)
        # In read-only mode SQLite can omit CHECK constraints from integrity_check.
        with closing(sqlite3.connect(pending.as_uri() + "?mode=rw", uri=True)) as copy:
            if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise CommandError("فشل فحص سلامة النسخة integrity_check.")
        with pending.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest().upper()
        if target.exists():
            raise CommandError(f"يوجد ملف بالاسم نفسه في {target}")
        pending.rename(target)
    return target, digest


class Command(BaseCommand):
    help = "إنشاء نسخة SQLite مؤرخة وفحص سلامتها. المجلد الافتراضي private/backups/."

    def add_arguments(self, parser):
        options = parser.add_mutually_exclusive_group()
        options.add_argument("folder", nargs="?", help="مجلد النسخ الاحتياطي")
        options.add_argument("--destination", help="مجلد النسخ الاحتياطي")

    def handle(self, *args, **options):
        source = Path(settings.DATABASES["default"]["NAME"])
        directory = options["folder"] or options["destination"] or settings.PRIVATE_DIR / "backups"
        try:
            target, digest = backup_database(source, Path(directory))
        except (OSError, sqlite3.Error, ValueError) as exc:
            raise CommandError(f"تعذّر إنشاء نسخة احتياطية من SQLite. {exc}") from exc
        self.stdout.write(f"PRAGMA integrity_check = ok\n{target}\nSHA-256 = {digest}")
