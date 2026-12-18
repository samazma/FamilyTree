from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from genealogy.models import Family, Marriage, Person, descendant_ids


class FamilyTreeModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.family = Family.objects.create(family_name="العظمة")
        cls.father = Person.objects.create(name="زيد", family=cls.family, female_flg=False)
        cls.mother = Person.objects.create(name="هند", family=cls.family, female_flg=True)

    def test_new_family_visible_and_missing_father_allowed_on_add_and_edit(self):
        self.assertFalse(self.family.hidden_flg)
        child = Person.objects.create(name="آمنة", female_flg=True, family=self.family)
        self.assertIsNone(child.father_id)
        child.father = self.father
        child.save()
        child.father = None
        child.save()
        child.refresh_from_db()
        self.assertIsNone(child.father_id)

    def test_two_children_can_share_sibling_order(self):
        for name in ("علاء", "سعيد"):
            Person.objects.create(
                family=self.family, name=name, father=self.father, sibling_order=2
            )
        self.assertEqual(self.father.children_as_father.count(), 2)

    def test_self_link_is_rejected_by_model_and_database(self):
        for role, person in (("father", self.father), ("mother", self.mother)):
            with self.subTest(role=role):
                setattr(person, role, person)
                with self.assertRaises(ValidationError) as error:
                    person.save()
                self.assertIn(role, error.exception.message_dict)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    Person.objects.filter(pk=person.pk).update(**{role: person})

    def test_cycle_through_both_parents_and_a_valid_shared_ancestor(self):
        brother = Person.objects.create(name="خالد", family=self.family, father=self.father)
        sister = Person.objects.create(
            name="نادية", family=self.family, female_flg=True, father=self.father
        )
        # An ancestor can occur on two independent branches of a pedigree.
        child = Person.objects.create(
            name="عمر", family=self.family, father=brother, mother=sister
        )
        self.assertEqual(
            descendant_ids(self.father.pk), {brother.pk, sister.pk, child.pk}
        )
        sister.father = child
        with self.assertRaises(ValidationError) as error:
            sister.clean()
        self.assertIn("father", error.exception.message_dict)
        self.father.father = child
        with self.assertRaises(ValidationError):
            self.father.save()

    def test_maternal_cycle_is_rejected(self):
        daughter = Person.objects.create(
            name="ريم", family=self.family, mother=self.mother, female_flg=True
        )
        self.mother.mother = daughter
        with self.assertRaises(ValidationError) as error:
            self.mother.clean()
        self.assertIn("mother", error.exception.message_dict)

    def test_sex_must_match_parent_and_spouse_roles(self):
        person = Person(
            name="عمر", family=self.family, father=self.mother, mother=self.father
        )
        with self.assertRaises(ValidationError) as error:
            person.clean()
        self.assertEqual(set(error.exception.message_dict), {"father", "mother"})
        with self.assertRaises(ValidationError) as error:
            Marriage(husband=self.mother, wife=self.father).clean()
        self.assertEqual(set(error.exception.message_dict), {"husband", "wife"})

    def test_parent_references_protect_deletion_and_sex_changes(self):
        Person.objects.create(
            name="سلام", family=self.family, father=self.father, mother=self.mother
        )
        with self.assertRaises(ProtectedError):
            self.family.delete()
        self.assert_roles_protected()

    def test_marriage_protects_both_roles_and_disallows_duplicates(self):
        Marriage.objects.create(husband=self.father, wife=self.mother)
        with self.assertRaises(ValidationError):
            Marriage.objects.create(husband=self.father, wife=self.mother)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Marriage.objects.bulk_create([Marriage(husband=self.father, wife=self.mother)])
        self.assert_roles_protected()

    def assert_roles_protected(self):
        for person in (self.father, self.mother):
            with self.subTest(person=person):
                with self.assertRaises(ProtectedError):
                    person.delete()
                person.female_flg = not person.female_flg
                with self.assertRaises(ValidationError) as error:
                    person.save()
                self.assertIn("female_flg", error.exception.message_dict)

    def test_years_are_nullable_four_digit_integers(self):
        self.father.birth_year, self.father.death_year = 1000, 9999
        self.father.save()
        for field, value in (("birth_year", 999), ("death_year", 10000)):
            with self.subTest(field=field):
                setattr(self.father, field, value)
                with self.assertRaises(ValidationError) as error:
                    self.father.save()
                self.assertIn(field, error.exception.message_dict)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    Person.objects.filter(pk=self.father.pk).update(**{field: value})
                self.father.refresh_from_db()

    def test_email_validation_runs_on_direct_save(self):
        self.father.email_address = "invalid-address"
        with self.assertRaises(ValidationError) as error:
            self.father.save()
        self.assertIn("email_address", error.exception.message_dict)
