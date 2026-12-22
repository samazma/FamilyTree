import hashlib
import json
import os
import shutil
import stat
from contextlib import nullcontext
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from genealogy.kinship import depths, kinship
from genealogy.models import Family, Marriage, Person


UI = ("index.html", "assets/tree.css", "assets/app.js", "assets/family.js")
DATA = "data/tree.v1.json"
SHARED = ["cabinet.css", "craft.js", "fonts/amiri-LICENSE.txt", "fonts/plex-LICENSE.txt"] + [
    f"fonts/{face}-{script}-{weight}.woff2"
    for face, weights in (("amiri", (400, 700)), ("plex", (400, 600)))
    for script in ("arabic", "latin") for weight in weights
]


def put(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def snapshot(root):
    return {
        path.relative_to(root).as_posix(): (
            hashlib.sha256(path.read_bytes()).digest(), path.stat().st_mtime_ns
        )
        for path in root.rglob("*") if path.is_file()
    }


def export(**options):
    call_command("export_site", stdout=StringIO(), **options)


class ExportTests(TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(self.settings(BASE_DIR=base, PRIVATE_DIR=base / "private"))
        self.source = base / "public_site" / "tree"
        self.site = base / "جذر الموقع"
        self.tree = self.site / "tree"
        self.config = base / "private" / "publish.json"
        put(self.config, json.dumps({"site_root": str(self.site)}, ensure_ascii=False).encode())
        for name in UI:
            put(self.source / name, name.encode())
        put(self.source / "data/records.js", b"CANARY-old")
        for name in SHARED:
            put(self.site / "assets" / name, name.encode())
        for name in ("index.html", "robots.txt", "wiki/page.html", "keep.txt"):
            put(self.site / name, b"original")
        self.family = Family.objects.create(family_name="عائلة")
        self.root = Person.objects.create(
            row_id=1, name="أَحمد", family=self.family, birth_year=1890, death_year=1960,
            facebook_url="https://www.facebook.com/example",
            linkedin_url="https://www.linkedin.com/in/example",
            country="CANARY-country", city="CANARY-city", note="سيرة منشورة",
            email_address="CANARY-mail@example.org", home_phone="CANARY-home",
            mobile_phone="CANARY-mobile", photo="CANARY-photo",
        )

    def data(self):
        return json.loads((self.tree / DATA).read_bytes())

    def test_one_select_exact_schema_and_repeatable_bytes(self):
        expected = {"schema_version": 1, "root_id": 1, "people": [{
            "row_id": 1, "name": "أَحمد", "family_name": "عائلة", "father_id": None,
            "birth_year": 1890, "death_year": 1960,
            "facebook_url": self.root.facebook_url, "linkedin_url": self.root.linkedin_url,
            "note": "سيرة منشورة", "wikipedia_url": None, "bio_url": None,
        }]}
        encoded = (json.dumps(expected, ensure_ascii=False, indent=2) + "\n").encode()
        for data_only in (False, True):
            with self.assertNumQueries(1) as queries:
                export(data_only=data_only)
            self.assertTrue(queries[0]["sql"].startswith("SELECT"))
            self.assertEqual((self.tree / DATA).read_bytes(), encoded)

    def test_generation_zero_is_visible_root_above_hassan(self):
        self.root.name = "حسن بك"
        muhammad = Person.objects.create(name="محمد بك الكبير", family=self.family, father=self.root)
        grandson = Person.objects.create(name="رجب", family=self.family, father=muhammad)
        qubadh = Person.objects.create(name="قباذ", family=self.family)
        self.root.father = qubadh
        self.root.save()
        siblings = [
            Person.objects.create(name=name, family=self.family, father=self.root, female_flg=name == "زاهدة")
            for name in ("مراد", "درويش", "عثمان", "قباذ بلوكباشي", "إسكندر", "سنان", "علي", "زاهدة")
        ]

        export(data_only=True)
        data = self.data()
        self.assertEqual(data["root_id"], self.root.pk)  # v1 generation anchor
        people = data["people"]
        self.assertEqual(people[0]["name"], "قباذ")
        fathers = {p["row_id"]: p["father_id"] for p in people}
        self.assertEqual([pk for pk, father in fathers.items() if father is None], [qubadh.pk])
        self.assertEqual(fathers[self.root.pk], qubadh.pk)
        levels = depths(fathers)
        self.assertEqual([levels[p.pk] for p in (qubadh, self.root, muhammad, grandson)], [0, 1, 2, 3])
        for sibling in siblings:
            self.assertEqual(levels[sibling.pk], 2)
            self.assertEqual(kinship(sibling.pk, grandson.pk, fathers).ancestor_id, self.root.pk)

    def test_private_note_never_reaches_public_json(self):
        sentinel = "CANARY-private-note"
        Person.objects.filter(pk=self.root.pk).update(private_note=sentinel)
        for data_only in (False, True):
            with self.subTest(data_only=data_only):
                export(data_only=data_only)
                person, = self.data()["people"]
                self.assertEqual(person["row_id"], self.root.pk)
                self.assertNotIn("private_note", person)
                self.assertEqual(person["note"], self.root.note)
                raw = (self.tree / DATA).read_text(encoding="utf-8")
                self.assertNotIn('"private_note"', raw)
                self.assertNotIn(sentinel, raw)
                self.assertIn(self.root.note, raw)

    def test_biography_and_wikipedia_are_public_without_private_notes(self):
        self.root.wikipedia_url = "https://ar.wikipedia.org/wiki/دمشق"
        self.root.bio_url = "https://example.org/سيرة?ref=1"
        self.root.private_note = "CANARY-review"
        self.root.save()
        self.root.refresh_from_db()
        for data_only in (True, False):
            export(data_only=data_only)
            person, = self.data()["people"]
            self.assertEqual(person["wikipedia_url"], "https://ar.wikipedia.org/wiki/دمشق")
            self.assertEqual(person["bio_url"], "https://example.org/سيرة?ref=1")
            self.assertEqual(person["note"], "سيرة منشورة")
            self.assertNotIn("private_note", person)
            self.assertNotIn(b"CANARY", (self.tree / DATA).read_bytes())

    def test_reference_links_checked_by_model_and_export_before_replacement(self):
        cases = json.loads((Path(__file__).resolve().parents[2] /
                            "public_site/checks/reference_urls.json").read_text(encoding="utf8"))
        for pk in (103, 562):
            Person.objects.create(row_id=pk, name="تجربة", family=self.family)
        for pk, field, url in cases["valid"]:
            with self.subTest(field=field, pk=pk, url=url):
                obj = Person.objects.get(pk=pk)
                setattr(obj, field, url)
                obj.save()
                export(data_only=True)
                item = next(p for p in self.data()["people"] if p["row_id"] == pk)
                self.assertEqual(item[field], url)
        before = snapshot(self.site)
        for pk, field, url in cases["invalid"]:
            with self.subTest(field=field, pk=pk, url=url):
                obj = Person.objects.get(pk=pk)
                previous = getattr(obj, field)
                setattr(obj, field, url)
                with self.assertRaises(ValidationError) as error:
                    obj.save()
                self.assertIn(field, error.exception.message_dict)
                row = Person.objects.filter(pk=pk)
                row.update(**{field: url})  # Simulate an invalid value from a legacy source.
                for mode in (True, False):
                    with self.assertRaises(CommandError) as caught:
                        export(data_only=mode)
                    self.assertIn(field, str(caught.exception))
                    self.assertIn(f"row_id={pk}", str(caught.exception))
                    self.assertNotIn(url, str(caught.exception))
                    self.assertEqual(snapshot(self.site), before)
                row.update(**{field: previous})

    def test_social_urls_checked_before_replacing_any_file(self):
        cases = json.loads((Path(__file__).resolve().parents[2] /
                            "public_site/checks/social_urls.json").read_text(encoding="utf8"))
        row = Person.objects.filter(pk=self.root.pk)
        for url in cases["valid"]:
            row.update(facebook_url=url, linkedin_url=url)
            export(data_only=True)
            person = self.data()["people"][0]
            self.assertEqual((person["facebook_url"], person["linkedin_url"]), (url, url))
        export()
        before = snapshot(self.site)
        for field in ("facebook_url", "linkedin_url"):
            for url in cases["invalid"]:
                row.update(**{field: url})
                for data_only in (False, True):
                    with self.subTest(field=field, url=url, data_only=data_only):
                        with self.assertRaises(CommandError) as caught:
                            export(data_only=data_only)
                        self.assertIn("row_id=1", str(caught.exception))
                        self.assertIn(field, str(caught.exception))
                        self.assertNotIn(url, str(caught.exception))
                        self.assertEqual(snapshot(self.site), before)
            row.update(**{field: ""})
        export()
        for field in ("facebook_url", "linkedin_url"):
            self.assertIsNone(self.data()["people"][0][field])

    def test_invalid_social_url_on_hidden_person_is_not_exported(self):
        hidden = Family.objects.create(family_name="أخرى", hidden_flg=True)
        Person.objects.create(name="مخفي", family=hidden, facebook_url="ftp://example.com")
        export()
        self.assertEqual([p["row_id"] for p in self.data()["people"]], [self.root.pk])

    def test_visibility_order_and_no_private_values(self):
        hidden = Family.objects.create(family_name="CANARY-family", hidden_flg=True)
        other = Family.objects.create(family_name="أخرى")
        father = Person.objects.create(row_id=4, name="CANARY-father", family=hidden, father=self.root,
                                       note="CANARY-note", bio_url="https://example.org/CANARY")
        mother = Person.objects.create(row_id=5, name="CANARY-mother", family=hidden, female_flg=True)
        Marriage.objects.create(husband=father, wife=mother, notes="CANARY-marriage")
        child = Person.objects.create(
            row_id=10, name="ابن", family=other, father=father, mother=mother, sibling_order=-9,
        )
        Person.objects.create(row_id=6, name="حفيدة", family=other, father=child, female_flg=True)
        for pk, order in ((7, 2), (8, None), (9, 2), (12, -1)):
            Person.objects.create(
                row_id=pk, name="ولد", family=other, father=self.root, sibling_order=order,
            )
        export()
        people = self.data()["people"]
        self.assertEqual([p["row_id"] for p in people], [1, 10, 12, 7, 9, 8, 6])
        self.assertEqual(people[1], {
            "row_id": 10, "name": "ابن", "family_name": "أخرى", "father_id": None,
            "birth_year": None, "death_year": None, "facebook_url": None, "linkedin_url": None,
            "note": None, "wikipedia_url": None, "bio_url": None,
        })
        for path in self.site.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"CANARY", path.read_bytes())
        Family.objects.filter(pk=self.family.pk).update(hidden_flg=True)
        export(data_only=True)
        self.assertIsNone(self.data()["root_id"])
        self.assertEqual([p["father_id"] for p in self.data()["people"]], [None] * 5 + [10])
        Family.objects.update(hidden_flg=True)
        export(data_only=True)
        self.assertEqual(self.data(), {"schema_version": 1, "root_id": None, "people": []})
        Family.objects.filter(pk=hidden.pk).update(hidden_flg=False)
        export(data_only=True)
        self.assertEqual([p["row_id"] for p in self.data()["people"]], [4, 5])

    def test_only_selected_files_change_and_no_shell_or_subprocess(self):
        for name in (*UI, DATA, "extra", "assets/extra", "data/extra"):
            put(self.tree / name, b"old")
        before = snapshot(self.site)
        with patch("subprocess.Popen") as popen, patch("os.system") as system:
            export()
            full = snapshot(self.site)
            self.assertEqual(set(before), set(full))
            self.assertEqual({p for p in full if full[p] != before[p]}, {f"tree/{p}" for p in (*UI, DATA)})
            for name in UI:
                self.assertEqual((self.tree / name).read_bytes(), name.encode())
            Person.objects.update(name="تغيير")
            export(data_only=True)
            after = snapshot(self.site)
            self.assertEqual(set(after), set(full))
            self.assertEqual({p for p in after if after[p] != full[p]}, {f"tree/{DATA}"})
            self.assertEqual(self.data()["people"][0]["name"], "تغيير")
            popen.assert_not_called()
            system.assert_not_called()

    def test_override_does_not_read_or_edit_config_and_data_only_needs_no_assets(self):
        other = self.site.parent / "موقع آخر"
        other.mkdir()
        self.config.write_bytes(b"broken")
        before = snapshot(self.site)
        export(site_root=str(other), data_only=True)
        self.assertEqual(set(snapshot(other)), {f"tree/{DATA}"})
        self.assertEqual(snapshot(self.site), before)
        self.assertEqual(self.config.read_bytes(), b"broken")

    def test_invalid_or_missing_destination_never_writes(self):
        self.config.unlink()
        self.tree.mkdir()
        for raw in (None, "bad json", "[]", "{}", '{"site_root": ""}', '{"site_root": 7}',
                    json.dumps({"site_root": str(self.tree)}),
                    json.dumps({"site_root": str(self.site / "missing")})):
            if raw is not None:
                self.config.write_text(raw, encoding="utf-8")
            with self.subTest(raw=raw), self.assertRaises(CommandError):
                export(data_only=True)
            self.assertEqual(list(self.tree.iterdir()), [])
            self.assertFalse((self.site / "missing").exists())

    def test_full_requires_shared_files_and_sources_before_any_write(self):
        for directory, files in ((self.site / "assets", SHARED), (self.source, UI)):
            for name in files:
                path = directory / name
                path.unlink()
                with self.subTest(name=name), self.assertRaisesRegex(CommandError, path.name):
                    export()
                self.assertFalse(self.tree.exists())
                put(path, name.encode())

    def test_redirected_tree_and_subfolders_are_rejected(self):
        for folder in (self.tree, self.tree / "data", self.tree / "assets"):
            folder.parent.mkdir(exist_ok=True)
            before = snapshot(self.site)
            if os.name == "nt":
                import _winapi
                _winapi.CreateJunction(str(self.site), str(folder))
            else:
                folder.symlink_to(self.site, target_is_directory=True)
            try:
                for data_only in ([False] if folder.name == "assets" else [False, True]):
                    with self.subTest(folder=folder, data_only=data_only), self.assertRaises(CommandError):
                        export(data_only=data_only)
            finally:
                if os.name == "nt":
                    folder.rmdir()
                else:
                    folder.unlink()
            self.assertEqual(snapshot(self.site), before)

    def test_symlink_at_data_file_is_rejected_in_both_modes(self):
        target = self.tree / DATA
        target.parent.mkdir(parents=True)
        outside = self.site / "index.html"
        link = nullcontext()
        try:
            target.symlink_to(outside)
        except OSError as exc:
            # Windows can deny creation of file symlinks without Developer Mode.
            if getattr(exc, "winerror", None) != 1314:
                raise
            lstat = Path.lstat
            link = patch.object(Path, "lstat", lambda p: (
                Mock(st_mode=stat.S_IFLNK) if p == target else lstat(p)
            ))
        before = snapshot(self.site)
        with link:
            for data_only in (True, False):
                with self.assertRaisesRegex(CommandError, "رابط"):
                    export(data_only=data_only)
        self.assertEqual(snapshot(self.site), before)

    def test_mid_publish_failure_restores_old_files_and_removes_new_files(self):
        for name in ("index.html", "assets/family.js", DATA):
            put(self.tree / name, b"old")
        before = snapshot(self.site)
        replace = os.replace
        writes = []

        def fail_last(source, target):
            writes.append(target)
            if target == self.tree / DATA:
                raise PermissionError("busy")
            replace(source, target)

        with patch("os.replace", side_effect=fail_last), self.assertRaises(CommandError):
            export()
        self.assertIn(self.tree / "index.html", writes)
        self.assertIn(self.tree / "assets/app.js", writes)
        self.assertEqual(snapshot(self.site), before)
        self.assertEqual(list(self.config.parent.iterdir()), [self.config])

    def test_failed_restore_keeps_private_copy_and_continues_rollback(self):
        name = "assets/family.js"
        failed = self.tree / name
        replace, copy = os.replace, shutil.copy2

        def fail_last(source, target):
            if target == self.tree / DATA:
                raise PermissionError("publish busy")
            if fault == "replace" and target == failed and source.read_bytes() == b"previous":
                raise PermissionError("restore busy")
            return replace(source, target)

        def fail_restore_copy(source, target):
            if fault == "copy" and source != failed and source.read_bytes() == b"previous":
                raise OSError("restore full")
            return copy(source, target)

        put(self.tree / "index.html", b"old index")
        put(self.tree / DATA, b"old data")
        for fault, detail in (("replace", "restore busy"), ("copy", "restore full")):
            with self.subTest(fault=fault):
                put(failed, b"previous")
                before = snapshot(self.site)
                private = set(self.config.parent.iterdir())
                with patch("os.replace", side_effect=fail_last), patch("shutil.copy2", side_effect=fail_restore_copy):
                    with self.assertRaises(CommandError) as caught:
                        export()
                message = str(caught.exception)
                self.assertIn("publish busy", message)
                self.assertIn(detail, message)
                self.assertIn(str(failed), message)
                recovery, = set(self.config.parent.iterdir()) - private
                self.assertIn(str(recovery), message)
                self.assertEqual((recovery / name).read_bytes(), b"previous")
                self.assertEqual(failed.read_bytes(), name.encode())
                after = snapshot(self.site)
                self.assertEqual(set(after), set(before))
                self.assertEqual({p for p in before if after[p] != before[p]}, {f"tree/{name}"})
                self.assertFalse(list(self.tree.glob(".publish-*")))

    def test_cleanup_errors_preserve_failed_publish_and_restore_details(self):
        index = self.tree / "index.html"
        put(index, b"previous")
        replace = os.replace

        def fail_publish_and_restore(source, target):
            if target == self.tree / DATA:
                raise PermissionError("publish busy")
            if target == index and source.read_bytes() == b"previous":
                raise PermissionError("restore busy")
            return replace(source, target)

        def fail_rmdir(path):
            raise PermissionError(f"{path.name} busy")

        with (
            patch("os.replace", side_effect=fail_publish_and_restore),
            patch("shutil.rmtree", side_effect=PermissionError("[WinError 32] staging busy")),
            patch.object(Path, "rmdir", fail_rmdir),
            self.assertRaises(CommandError) as caught,
        ):
            export()
        recovery, = set(self.config.parent.iterdir()) - {self.config}
        self.assertEqual((recovery / "index.html").read_bytes(), b"previous")
        message = str(caught.exception)
        for detail in ("publish busy", str(self.tree / DATA), "restore busy", str(index), str(recovery),
                       "[WinError 32] staging busy", "assets busy", "data busy"):
            self.assertIn(detail, message)

    def test_locked_backup_after_successful_rollback_keeps_publish_error(self):
        put(self.tree / DATA, b"previous")
        remove = shutil.rmtree

        def fail_backup_cleanup(path, *args, **kwargs):
            if Path(path).parent == self.config.parent:
                raise PermissionError("backup busy")
            return remove(path, *args, **kwargs)

        with (
            patch("os.replace", side_effect=PermissionError("publish busy")),
            patch("shutil.rmtree", side_effect=fail_backup_cleanup),
            self.assertRaises(CommandError) as caught,
        ):
            export(data_only=True)
        self.assertIn("publish busy", str(caught.exception))
        self.assertIn("backup busy", str(caught.exception))
        self.assertEqual((self.tree / DATA).read_bytes(), b"previous")
        self.assertFalse(list(self.tree.glob(".publish-*")))

    def test_cleanup_error_after_success_is_reported(self):
        with patch("shutil.rmtree", side_effect=PermissionError("staging busy")):
            with self.assertRaisesRegex(CommandError, "staging busy"):
                export(data_only=True)
        self.assertEqual(self.data()["root_id"], 1)

    def test_failed_removal_of_new_file_does_not_hide_recovery_path(self):
        index = self.tree / "index.html"
        put(index, b"old index")
        locked = self.tree / "assets/tree.css"
        replace, unlink = os.replace, Path.unlink

        def fail_publish(source, target):
            if target == self.tree / "assets/app.js":
                raise OSError("publish busy")
            return replace(source, target)

        def fail_removal(path, *args, **kwargs):
            if path == locked:
                raise PermissionError("removal busy")
            return unlink(path, *args, **kwargs)

        with patch("os.replace", side_effect=fail_publish), patch.object(Path, "unlink", fail_removal):
            with self.assertRaises(CommandError) as caught:
                export()
        message = str(caught.exception)
        self.assertIn("publish busy", message)
        self.assertIn("removal busy", message)
        self.assertIn(str(locked), message)
        recovery, = set(self.config.parent.iterdir()) - {self.config}
        self.assertIn(str(recovery), message)
        self.assertEqual(index.read_bytes(), b"old index")
        self.assertFalse((self.tree / "data").exists())
        self.assertFalse(list(self.tree.glob(".publish-*")))

    def test_backups_stay_outside_website_and_are_discarded_after_success(self):
        put(self.tree / DATA, b"previous")
        before = snapshot(self.site)
        with self.settings(PRIVATE_DIR=self.site / "assets"), self.assertRaises(CommandError):
            export(site_root=str(self.site), data_only=True)
        self.assertEqual(snapshot(self.site), before)
        export(data_only=True)
        self.assertEqual(list(self.config.parent.iterdir()), [self.config])

    def test_backup_failure_prevents_any_replacement(self):
        put(self.tree / DATA, b"previous")
        before = snapshot(self.site)
        with patch("shutil.copy2", side_effect=OSError("private full")), patch("os.replace") as replace:
            with self.assertRaisesRegex(CommandError, "private full"):
                export()
            replace.assert_not_called()
        self.assertEqual(snapshot(self.site), before)
        self.assertEqual(list(self.config.parent.iterdir()), [self.config])

    def test_failed_staging_leaves_no_output(self):
        before = snapshot(self.site)
        with patch.object(Path, "write_bytes", side_effect=OSError("full")), self.assertRaisesRegex(CommandError, "full"):
            export()
        self.assertEqual(snapshot(self.site), before)
        self.assertFalse(self.tree.exists())

    def test_truncated_data_only_write_keeps_previous_version(self):
        put(self.tree / DATA, b"last good version")
        before = snapshot(self.site)
        write = Path.write_bytes
        with patch.object(Path, "write_bytes", lambda p, data: write(p, data[:-1])):
            with self.assertRaisesRegex(CommandError, "التحقق"):
                export(data_only=True)
        self.assertEqual(snapshot(self.site), before)
