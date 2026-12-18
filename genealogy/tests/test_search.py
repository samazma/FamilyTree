from django.test import TestCase

from genealogy.models import Family, Marriage, Person
from genealogy.search import (
    normalize, person_label, role_candidates, search_families, search_marriages, search_people,
)


class ArabicSearchTests(TestCase):
    def test_arabic_search_key(self):
        self.assertEqual(normalize("  أَحْمَـد\tإِبْراهيم  آمنة   مُوسى "), "احمد ابراهيم امنه موسي")
        self.assertEqual(normalize("خديجة"), normalize("خديجه"))
        self.assertEqual(normalize("العظَمة"), normalize("العظمة"))

    def test_both_spellings_find_the_same_830_people_without_changing_data(self):
        family = Family.objects.create(family_name="العظَمة")
        other = Family.objects.create(family_name="تركمان")
        Person.objects.bulk_create([Person(name="شخص", family=family) for _ in range(830)])
        Person.objects.create(name="آخر", family=other)
        qs = Person.objects.filter(family__hidden_flg=False)
        expected = set(qs.filter(family=family).values_list("pk", flat=True))
        self.assertEqual(len(expected), 830)
        for query in ("العظمة", "العظَمة", "العـظمـه"):
            hits = search_people(qs, query).values_list("pk", flat=True)
            self.assertEqual(set(hits), expected)
        family.refresh_from_db()
        self.assertEqual(family.family_name, "العظَمة")


class RelatedPeopleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.family = Family.objects.create(family_name="العظَمة")
        cls.other = Family.objects.create(family_name="تركمان")
        cls.hidden = Family.objects.create(family_name="أُسرة", hidden_flg=True)
        cls.grandfather = Person.objects.create(name="إبراهيم", family=cls.hidden)
        cls.father = Person.objects.create(name="أمين", family=cls.family, father=cls.grandfather)
        cls.uncle = Person.objects.create(name="عم", family=cls.other)
        cls.mother = Person.objects.create(
            name="آمنة", family=cls.hidden, female_flg=True, father=cls.grandfather
        )
        cls.son = Person.objects.create(
            name="موسى", family=cls.family, father=cls.father, mother=cls.mother
        )
        cls.daughter = Person.objects.create(
            name="هند", family=cls.other, father=cls.father, female_flg=True
        )
        cls.grandson = Person.objects.create(name="حفيد", family=cls.family, mother=cls.daughter)
        cls.marriage = Marriage.objects.create(husband=cls.father, wife=cls.mother)

    def test_main_search_does_not_match_hidden_father_or_hidden_family(self):
        visible = Person.objects.filter(family__hidden_flg=False)
        self.assertFalse(search_people(visible, "ابراهيم").exists())
        self.assertFalse(search_people(visible, "اسرة").exists())
        self.assertEqual(search_people(visible, "موسي   امين العظمة").get(), self.son)
        self.assertEqual(search_people(visible, str(self.son.pk)).get(), self.son)
        self.assertNotIn("إبراهيم", person_label(self.father, hide_hidden_fathers=True))
        self.hidden.hidden_flg = False
        self.hidden.save()
        self.assertIn(self.father, search_people(visible, "ابراهيم"))

    def test_family_and_marriage_search_include_both_spouses_and_their_families(self):
        self.assertEqual(search_families(Family.objects.all(), "اسره").get(), self.hidden)
        for term in ("امنه", "امين", "اسره", "العظمه", "امنه  العظمة"):
            self.assertEqual(search_marriages(Marriage.objects.all(), term).get(), self.marriage)

    def test_numeric_search_matches_the_id_not_digits_in_other_names(self):
        Person.objects.create(name=f"اسم {self.son.pk}", family=self.family)
        code = str(self.son.pk)
        for query in (code, code.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))):
            self.assertEqual(search_people(Person.objects.all(), query).get(), self.son)

    def test_father_requires_selected_family_and_excludes_all_descendants(self):
        self.assertFalse(role_candidates("father").exists())
        choices = role_candidates("father", family_id=str(self.family.pk), person_id=str(self.father.pk))
        self.assertFalse(choices.exists())
        self.assertEqual(list(role_candidates("father", family_id=self.other.pk)), [self.uncle])
        self.assertEqual(list(role_candidates("father", family_id=self.hidden.pk)), [self.grandfather])
        self.assertFalse(role_candidates("unknown").exists())

    def test_mother_and_wife_include_hidden_families_but_husband_excludes_them(self):
        self.assertEqual(set(role_candidates("mother")), {self.mother, self.daughter})
        self.assertEqual(list(role_candidates("mother", person_id=self.father.pk)), [self.mother])
        self.assertNotIn(self.mother, role_candidates("mother", person_id=self.mother.pk))
        self.assertEqual(set(role_candidates("wife")), {self.mother, self.daughter})
        self.assertEqual(set(role_candidates("husband")), {self.father, self.uncle, self.son, self.grandson})
        match = search_people(role_candidates("wife"), "ابراهيم امنه", hide_hidden_fathers=False).get()
        with self.assertNumQueries(0):
            label = person_label(match)
        for part in ("آمنة", "أُسرة", "إبراهيم", str(self.mother.pk)):
            self.assertIn(part, label)
