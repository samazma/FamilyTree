import hashlib
import sqlite3
from contextlib import closing
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase


class BackupTests(SimpleTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.private = Path(folder.name) / "private"
        self.private.mkdir()
        self.source = self.private / "family.sqlite3"
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("CREATE TABLE example (name TEXT)")
            db.execute("INSERT INTO example VALUES ('عائلة')")
            db.commit()
        self.enterContext(self.settings(PRIVATE_DIR=self.private))
        self.enterContext(patch.dict(settings.DATABASES["default"], NAME=self.source))

    def test_external_directory_consistent_copy_while_editor_is_open(self):
        with TemporaryDirectory() as external, closing(sqlite3.connect(self.source)) as editor:
            path = Path(external) / "نسخ العائلة" / "new folder"
            editor.execute("INSERT INTO example VALUES ('تغيير غير محفوظ')")
            out = StringIO()
            call_command("backup_db", str(path), stdout=out)
            [backup] = path.glob("*.sqlite3")
            self.assertRegex(backup.name, r"family-\d{8}-\d{6}")
            self.assertIn(str(backup), out.getvalue())
            self.assertIn(hashlib.sha256(backup.read_bytes()).hexdigest().upper(), out.getvalue())
            with closing(sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)) as copy:
                self.assertEqual(copy.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
                self.assertEqual(copy.execute("SELECT * FROM example").fetchall(), [("عائلة",)])
            self.assertEqual(editor.execute("SELECT count(*) FROM example").fetchone(), (2,))

    def test_default_directory_and_repeated_runs_preserve_previous_copy(self):
        path = self.private / "backups"
        call_command("backup_db", stdout=StringIO())
        [first] = path.glob("*.sqlite3")
        before = first.read_bytes()
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("INSERT INTO example VALUES ('إضافة')")
            db.commit()
        call_command("backup_db", destination=str(path), stdout=StringIO())
        self.assertEqual(first.read_bytes(), before)
        self.assertEqual(len(list(path.glob("*.sqlite3"))), 2)

    def test_missing_or_invalid_source_never_creates_a_successful_copy(self):
        with TemporaryDirectory() as external:
            self.source.unlink()
            with self.assertRaises(CommandError):
                call_command("backup_db", external)
            self.assertFalse(self.source.exists())
            self.source.write_bytes(b"not a database")
            with self.assertRaises(CommandError):
                call_command("backup_db", external)
            self.assertEqual(list(Path(external).iterdir()), [])

    def test_failed_integrity_check_does_not_publish_a_copy(self):
        # A readable database can still violate a CHECK constraint.
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("CREATE TABLE invalid (id INTEGER CHECK (id > 0))")
            db.execute("PRAGMA ignore_check_constraints=ON")
            db.execute("INSERT INTO invalid VALUES (0)")
            db.commit()
        with TemporaryDirectory() as external:
            with self.assertRaisesRegex(CommandError, "integrity_check"):
                call_command("backup_db", external)
            self.assertEqual(list(Path(external).iterdir()), [])
