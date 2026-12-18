import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from genealogy.importer import import_snapshot, prepare
from genealogy.management.commands import import_access
from genealogy.models import Family, Marriage, Person


def row(pk, female, **details):
    return {
        "ROW_ID": pk, "Family_ID": 7, "Name": f"اسم {pk}", "Female": female,
        "Parent_ID": 0, "Mother_ID": None, "Order": None, "Depth": None,
        "Birth": None, "Birth_AH": None, "Death": None, "Death_AH": None,
        "Country": None, "City": None, "Note": None, "EmailAddress": None,
        "HomePhone": None, "MobilePhone": None, "Photo": None, **details,
    }


def source_data():
    return {
        "Last_Name": [
            {"ROW_ID": 7, "Family_Name": "العظَمة", "Enabled": False},
            {"ROW_ID": 11, "Family_Name": "أخرى", "Enabled": True},
            {"ROW_ID": 34, "Family_Name": "تركمان"},
        ],
        "Family": [
            row(5, True, Parent_ID=1, Mother_ID=75, Birth_AH="1445", Death_AH="11؟؟"),
            row(75, True, Family_ID=11, EmailAddress="test@example.org", Birth="1980", Birth_AH="1401"),
            row(1, False, Family_ID=34, Note="نص", HomePhone="0100"),
        ],
        "Marriage": [{"Husband_ID": 1, "Wife_ID": 75, "Notes": "تاريخي"}],
    }


class MigrationTests(TestCase):
    def test_blank_gregorian_with_ambiguous_hijri_identifies_the_hijri_field(self):
        raw = source_data()
        raw["Family"][0].update(Birth="   ", Birth_AH="11؟؟", Death_AH=None)
        warnings = []
        snapshot = prepare(raw, warnings)
        self.assertIsNone(snapshot.people[-1].birth_year)
        self.assertEqual(len(warnings), 1)
        self.assertIn("Birth_AH", warnings[0])
        self.assertIn("11؟؟", warnings[0])

    def test_independent_reconciliation_identifies_a_mapping_error(self):
        snapshot = prepare(source_data(), [])
        snapshot.people[-1].city = "مدينة لم ترد في المصدر"
        with self.assertRaisesRegex(ValidationError, "Person 5.*city"):
            import_snapshot(snapshot)
        self.assertFalse(Person.objects.exists())

    def test_report_can_be_recovered_when_final_destination_is_locked(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with self.settings(BASE_DIR=root), patch.object(import_access, "read_snapshot", return_value=source_data()):
                with patch.object(Path, "replace", side_effect=PermissionError), self.assertRaisesRegex(
                    CommandError, "اكتمل حفظ البيانات"
                ):
                    call_command("import_access")
            self.assertTrue((root / "Codex/MIGRATION_REPORT.tmp").is_file())
            self.assertEqual(Person.objects.count(), 3)

    def test_both_parents_first_and_all_fields_and_sequences(self):
        warnings = []
        snapshot = prepare(source_data(), warnings)
        self.assertEqual(snapshot.people[-1].pk, 5)
        self.assertIn("11؟؟", warnings[0])
        self.assertEqual(import_snapshot(snapshot), [
            ("Family", 3, 3, 34), ("Person", 3, 3, 75), ("Marriage", 1, 1, 1)
        ])
        self.assertEqual(set(Family.objects.filter(hidden_flg=False).values_list("pk", flat=True)), {7, 34})
        child = Person.objects.get(pk=5)
        self.assertEqual((child.father_id, child.mother_id), (1, 75))
        self.assertIsNone(child.father.father_id)
        self.assertEqual(child.father.home_phone, "0100")
        self.assertEqual(child.mother.birth_year, 1980)
        self.assertEqual(child.birth_year, 2024)
        self.assertIsNone(child.death_year)
        self.assertEqual(Marriage.objects.get().notes, "تاريخي")
        new_family = Family.objects.create(family_name="جديدة")
        new_person = Person.objects.create(name="مثال", family=new_family)
        new_marriage = Marriage.objects.create(husband=new_person, wife=child.mother)
        self.assertEqual((new_family.pk, new_person.pk, new_marriage.pk), (35, 76, 2))
        with self.assertRaises(ValidationError):
            import_snapshot(snapshot)
        self.assertTrue(Person.objects.filter(pk=76).exists())

    def test_interrupted_import_rolls_back_and_can_be_retried(self):
        def fail_at_marriages(*args, **kwargs):
            self.assertEqual(Person.objects.count(), 3)
            raise RuntimeError("interrupted")
        with patch.object(Marriage.objects, "bulk_create", side_effect=fail_at_marriages):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                import_snapshot(prepare(source_data(), []))
        for model in (Person, Family, Marriage):
            self.assertFalse(model.objects.exists())
        import_snapshot(prepare(source_data(), []))
        self.assertEqual(Person.objects.count(), 3)

    def test_missing_link_roles_cycle_and_duplicate_pair_rejected_on_import(self):
        for changes in ({"Parent_ID": 999}, {"Mother_ID": 1}, {"Parent_ID": 75}, {"Mother_ID": 5}):
            raw = source_data()
            raw["Family"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                prepare(raw, [])
        raw = source_data()
        raw["Family"][2]["Mother_ID"] = 5
        with self.assertRaisesRegex(ValidationError, "دورة"):
            prepare(raw, [])
        raw = source_data()
        raw["Marriage"][0].update(Husband_ID=75, Wife_ID=1)
        with self.assertRaisesRegex(ValidationError, "الجنس"):
            prepare(raw, [])
        raw = source_data()
        raw["Marriage"] *= 2
        with self.assertRaisesRegex(ValidationError, "تكرّر"):
            prepare(raw, [])

    def test_bad_email_produces_owner_report_without_inserting_rows(self):
        raw = source_data()
        raw["Family"][1]["EmailAddress"] = "invalid-address"
        def fake_extract(source, output):
            output.write_text(json.dumps(raw), encoding="utf-8")
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "family.mdb").write_bytes(b"synthetic")
            with self.settings(BASE_DIR=root, PRIVATE_DIR=root), patch.object(import_access, "extract", fake_extract):
                with self.assertRaises(CommandError):
                    call_command("import_access")
            report = (root / "Codex/MIGRATION_FAILED.md").read_text(encoding="utf-8")
            self.assertIn("invalid-address", report)
            self.assertIn("75", report)
            self.assertFalse(list(root.rglob("*.json")))
            self.assertFalse(Family.objects.exists())

    def test_hash_mismatch_rejects_snapshot_and_removes_temporary_json(self):
        def fake_extract(source, output):
            output.write_text("{}", encoding="utf-8")
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "synthetic.mdb"
            source.write_bytes(b"fixture")
            with self.settings(PRIVATE_DIR=root), patch.object(import_access, "extract", fake_extract), \
                    patch.object(import_access, "sha256", side_effect=["a", "a", "a", "b"]):
                with self.assertRaisesRegex(ValidationError, "بصمة"):
                    import_access.read_snapshot(source, [])
            self.assertFalse(list(root.glob("access-*")))
