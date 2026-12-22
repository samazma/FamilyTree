from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.urls import reverse

from genealogy.models import Family, Person


class BiographyUITests(TestCase):
    editors = (
        ("local:people_add", "local:people_edit"),
        ("admin:genealogy_person_add", "admin:genealogy_person_change"),
    )
    wikipedia = "https://ar.wikipedia.org/wiki/شخصية_تاريخية"
    biography = "https://example.org/biography?id=42&lang=ar"
    legacy = "http://www.albabtainpoeticprize.org/Encyclopedia/poet/1842.htm"

    @classmethod
    def setUpTestData(cls):
        cls.editor = User.objects.create_user("editor", is_staff=True)
        cls.editor.user_permissions.set(Permission.objects.filter(content_type__app_label="genealogy"))
        cls.family = Family.objects.create(family_name="أسرة")
        cls.data = {"name": "خليل", "family": cls.family.pk, "female_flg": "False"}

    def setUp(self):
        self.client.force_login(self.editor)

    def test_both_editors_show_public_links_and_note_visibility(self):
        for add, _ in self.editors:
            with self.subTest(route=add):
                page = self.client.get(reverse(add))
                self.assertContains(page, "الروابط العامة")
                self.assertContains(page, "تظهر هذه الروابط على الموقع العام")
                self.assertContains(page, "HTTPS")
                for label in ("رابط ويكيبيديا", "رابط السيرة أو المرجع", "ملاحظة عامة", "ملاحظة خاصة"):
                    self.assertContains(page, label)
                for name in ("wikipedia_url", "bio_url", "facebook_url", "linkedin_url"):
                    self.assertRegex(page.content.decode(), rf'<input[^>]*type="url"[^>]*name="{name}"')
                self.assertContains(page, "تظهر في بطاقة الشخص على الموقع العام")
                self.assertContains(page, "لا تُصدّر إلى الموقع")
                self.assertNotContains(page, "لا تُصدّر إلى الشجرة حالياً")

    def test_both_editors_save_and_clear_links_independently_of_notes(self):
        for add, edit in self.editors:
            with self.subTest(route=edit):
                data = {
                    **self.data, "note": "سيرة موجزة", "private_note": "تدقيق داخلي",
                    "facebook_url": "https://www.facebook.com/example",
                    "linkedin_url": "https://www.linkedin.com/in/example",
                }
                links = {"wikipedia_url": self.wikipedia, "bio_url": self.biography}
                created = self.client.post(reverse(add), {**data, **links})
                self.assertEqual(created.status_code, 302)
                person = Person.objects.get(bio_url=self.biography)
                url = reverse(edit, args=[person.pk])
                page = self.client.get(url)
                self.assertContains(page, self.wikipedia)
                self.assertContains(page, "https://example.org/biography?id=42&amp;lang=ar")
                for name in links:
                    links[name] = ""
                    saved = self.client.post(url, {
                        **data, **links, "version": person.updated_at.isoformat(),
                    })
                    self.assertEqual(saved.status_code, 302)
                    person.refresh_from_db()
                    self.assertEqual(person.wikipedia_url, links["wikipedia_url"])
                    self.assertEqual(person.bio_url, links["bio_url"])
                    for unchanged in ("note", "private_note", "facebook_url", "linkedin_url"):
                        self.assertEqual(getattr(person, unchanged), data[unchanged])

    def test_both_editors_reject_missing_schemes_and_new_http_links(self):
        for add, _ in self.editors:
            for scheme in ("", "//", "http://"):
                with self.subTest(route=add, scheme=scheme):
                    page = self.client.post(reverse(add), {
                        **self.data,
                        "wikipedia_url": self.wikipedia.replace("https://", scheme),
                        "bio_url": self.biography.replace("https://", scheme),
                    })
                    self.assertEqual(page.status_code, 200)
                    if add == "local:people_add":
                        form = page.context["form"]
                        self.assertRegex(
                            page.content.decode(),
                            r'<details[^>]* open>\s*<summary>.*</svg>\s*الروابط العامة',
                        )
                    else:
                        form = page.context["adminform"].form
                    self.assertEqual(set(form.errors), {"wikipedia_url", "bio_url"})
        self.assertFalse(Person.objects.exists())

    def test_both_editors_retain_the_exact_legacy_reference_only_on_its_record(self):
        person = Person.objects.create(pk=562, name="خليل", family=self.family)
        Person.objects.filter(pk=person.pk).update(bio_url=self.legacy)
        for add, edit in self.editors:
            with self.subTest(route=edit):
                data = {**self.data, "bio_url": self.legacy, "note": "سيرة موجزة"}
                url = reverse(edit, args=[person.pk])
                self.assertContains(self.client.get(url), self.legacy)
                saved = self.client.post(url, {**data, "version": person.updated_at.isoformat()})
                self.assertEqual(saved.status_code, 302)
                person.refresh_from_db()
                self.assertEqual((person.bio_url, person.note), (self.legacy, data["note"]))
                self.assertEqual(self.client.post(reverse(add), data).status_code, 200)
                self.assertEqual(Person.objects.count(), 1)
