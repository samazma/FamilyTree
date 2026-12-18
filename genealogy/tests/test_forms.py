from django.test import TestCase
from django.urls import reverse

from genealogy.forms import FamilyForm, MarriageForm, PersonForm
from genealogy.models import Family, Marriage, Person


class SharedFormTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.family = Family.objects.create(family_name="أسرة")
        cls.other = Family.objects.create(family_name="أخرى")
        cls.hidden = Family.objects.create(family_name="مخفية", hidden_flg=True)
        cls.root = Person.objects.create(name="حسن بك", family=cls.family)
        cls.saved_father = Person.objects.create(name="أب قديم", family=cls.other)
        cls.child = Person.objects.create(
            family=cls.family, name="ابن", father=cls.saved_father
        )
        cls.husband = Person.objects.create(name="زوج قديم", family=cls.hidden)
        cls.mother = Person.objects.create(name="أم", family=cls.hidden, female_flg=True)
        cls.marriage = Marriage.objects.create(husband=cls.husband, wife=cls.mother)

    def person_data(self, **fields):
        return {
            "name": "ابن", "female_flg": "False", "family": self.family.pk,
            "version": self.child.updated_at.isoformat(), **fields,
        }

    def test_historical_father_can_be_kept_but_not_assigned_to_another_child(self):
        initial = PersonForm(instance=self.child)
        self.assertIn("أب قديم", str(initial["father"]))
        data = self.person_data(father=self.saved_father.pk, city="دمشق")
        form = PersonForm(data, instance=self.child)
        self.assertTrue(form.is_valid(), form.errors)
        saved = form.save()
        self.assertEqual((saved.father_id, saved.city), (self.saved_father.pk, "دمشق"))
        self.assertIn("father", PersonForm(data).errors)
        # Changing to another family cannot carry an old, unrelated father.
        switch = self.person_data(family=self.hidden.pk, show_hidden="on", father=self.saved_father.pk)
        self.assertIn("father", PersonForm(switch, instance=saved).errors)

    def test_explicit_family_expansion_uses_the_same_father_rule_even_if_hidden(self):
        data = self.person_data(family=self.hidden.pk, father=self.husband.pk)
        self.assertIn("family", PersonForm(data).errors)
        form = PersonForm({**data, "show_hidden": "on"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().father_id, self.husband.pk)
        wrong = PersonForm({**data, "show_hidden": "on", "father": self.root.pk})
        self.assertIn("father", wrong.errors)

    def test_no_family_yields_no_father_and_mothers_include_hidden_families(self):
        blank = PersonForm()
        self.assertFalse(blank.fields["father"].queryset.exists())
        self.assertIn(self.mother, blank.fields["mother"].queryset)
        form = PersonForm(self.person_data(father=self.root.pk, mother=self.mother.pk))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().mother_id, self.mother.pk)

    def test_hidden_husband_is_only_accepted_as_an_existing_link(self):
        data = {
            "husband": self.husband.pk, "wife": self.mother.pk,
            "notes": "تحديث", "version": self.marriage.updated_at.isoformat(),
        }
        self.assertIn("husband", MarriageForm(data).errors)
        existing = MarriageForm(data, instance=self.marriage)
        self.assertTrue(existing.is_valid(), existing.errors)
        self.assertIn(self.husband.name, str(existing["husband"]))
        self.assertEqual(existing.save().husband_id, self.husband.pk)
        fresh = MarriageForm({**data, "husband": self.root.pk})
        self.assertTrue(fresh.is_valid(), fresh.errors)
        self.assertEqual(fresh.save().wife_id, self.mother.pk)

    def test_invalid_or_dangling_lookup_values_do_not_render_an_unselected_id(self):
        invalid = PersonForm(self.person_data(father=self.husband.pk, mother="missing"))
        self.assertIn("father", invalid.errors)
        self.assertIn("mother", invalid.errors)
        self.assertNotIn(self.husband.name, str(invalid["father"]))
        self.assertNotIn('value="missing"', str(invalid["mother"]))

    def test_edit_compares_timestamp_to_database_even_if_instance_is_stale(self):
        form = FamilyForm(
            {"family_name": "اسم قديم", "version": self.family.updated_at.isoformat()},
            instance=self.family,
        )
        changed = Family.objects.get(pk=self.family.pk)
        changed.family_name = "اسم مختلف"
        changed.save()
        self.assertFalse(form.is_valid())
        self.assertIn("حدّث الصفحة", str(form.non_field_errors()))

    def test_hidden_choices_are_not_in_the_initial_markup_and_need_an_editor_session(self):
        form = PersonForm()
        self.assertNotIn(self.hidden.family_name, str(form["family"]))
        url = reverse("admin:genealogy_person_hidden_families")
        self.assertEqual(self.client.get(url).status_code, 302)
