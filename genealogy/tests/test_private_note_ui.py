from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.urls import reverse

from genealogy.models import Family, Person


class PrivateNoteUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.editor = User.objects.create_user("editor", is_staff=True)
        cls.editor.user_permissions.set(Permission.objects.filter(content_type__app_label="genealogy"))
        cls.family = Family.objects.create(family_name="العظَمة")
        cls.root = Person.objects.create(family=cls.family, name="حسن بك", note="سيرة موجزة")
        cls.person = Person.objects.create(
            family=cls.family, name="خليل", father=cls.root,
            note="وصف تاريخي", private_note="تدقيق داخلي",
        )
        hidden = Family.objects.create(family_name="محجوبة", hidden_flg=True)
        Person.objects.create(family=hidden, name="خليل", private_note="تدقيق آخر")

    def setUp(self):
        self.client.force_login(self.editor)

    def test_private_note_filter_in_both_lists_preserves_visibility_and_search(self):
        for route in ("local:people", "admin:genealogy_person_changelist"):
            with self.subTest(route=route):
                url = reverse(route)
                self.assertContains(self.client.get(url), "مع ملاحظة خاصة")
                for query, expected in (("", [self.person]), ("خَلِيل", [self.person]), ("عمر", [])):
                    response = self.client.get(url, {"has_private_note": "1", "q": query})
                    self.assertNotContains(response, self.person.private_note)
                    if route == "local:people":
                        results = response.context["page"].object_list
                        self.assertContains(response, 'class="reset"')
                    else:
                        results = response.context["cl"].result_list
                    self.assertEqual(list(results), expected)

    def test_both_editors_can_save_and_clear_private_note_without_changing_general_note(self):
        for route in ("local:people_edit", "admin:genealogy_person_change"):
            with self.subTest(route=route):
                url = reverse(route, args=[self.person.pk])
                form_page = self.client.get(url)
                self.assertContains(form_page, "ملاحظة عامة")
                self.assertContains(form_page, "ملاحظة خاصة")
                self.assertContains(form_page, 'name="private_note"')
                for value in ("مراجعة النسب", ""):
                    saved = self.client.post(url, {
                        "version": self.person.updated_at.isoformat(),
                        "name": self.person.name, "family": self.family.pk, "father": self.root.pk,
                        "female_flg": "False", "note": "وصف تاريخي", "private_note": value,
                    })
                    self.assertEqual(saved.status_code, 302)
                    self.person.refresh_from_db()
                    self.assertEqual((self.person.note, self.person.private_note), ("وصف تاريخي", value))
                self.assertEqual(self.client.get("/", {"has_private_note": "1"}).context["page"].paginator.count, 0)
