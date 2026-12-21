from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.urls import reverse

from genealogy.models import Family, Marriage, Person


class EditorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user("editor", is_staff=True)
        cls.staff.user_permissions.set(Permission.objects.filter(content_type__app_label="genealogy"))
        cls.a = Family.objects.create(family_name="العظَمة")
        cls.b = Family.objects.create(family_name="تركمان")
        cls.h = Family.objects.create(family_name="أخرى", hidden_flg=True)
        cls.root = Person.objects.create(name="حسن بك", family=cls.b)
        cls.old = Person.objects.create(name="علي", family=cls.a, father=cls.root)
        cls.son = Person.objects.create(name="عمر", family=cls.a, father=cls.old, sibling_order=2)
        cls.mom = Person.objects.create(name="سميرة", family=cls.h, female_flg=True)
        cls.hidden = Person.objects.create(name="سرّي", family=cls.h)
        cls.other = Person.objects.create(name="مولود", family=cls.a, father=cls.hidden)
        cls.pair = Marriage.objects.create(husband=cls.hidden, wife=cls.mom)

    def setUp(self):
        self.client.force_login(self.staff)

    def test_lists_and_lookups_require_login_and_local_requests(self):
        self.assertEqual(self.client.get("/", REMOTE_ADDR="192.0.2.3").status_code, 403)
        self.client.logout()
        for path in ("/", "/lookup/", "/families/", "/marriages/", "/preview/", "/people/add/"):
            self.assertEqual(self.client.get(path).status_code, 302)
        self.assertContains(self.client.get("/login/"), "تسجيل الدخول")

    def test_list_filters_normalize_and_hide_people_and_search_terms(self):
        self.assertEqual(self.client.get("/").context["page"].paginator.count, 4)
        for query, count in (("العظمة", 3), ("العظَمة", 3), ("سري", 0)):
            with self.subTest(query=query):
                r = self.client.get("/", {"q":query})
                self.assertEqual(r.context["page"].paginator.count, count)
                self.assertNotContains(r, self.hidden.name)
        self.assertEqual(self.client.get("/", {"family":self.h.pk}).context["page"].paginator.count, 0)
        self.assertContains(self.client.get("/", {"depth":"unknown"}), self.other.name)
        self.assertNotContains(self.client.get("/", {"depth":2}), self.son.name)
        self.assertContains(self.client.get("/families/", {"q":"اخري"}), self.h.family_name)
        self.assertContains(self.client.get("/marriages/", {"q":"سميره"}), self.mom.name)

    def test_all_matching_relatives_are_reachable_even_with_identical_names(self):
        women = Person.objects.bulk_create([
            Person(name="آمِنَة", family=self.h, female_flg=True) for _ in range(31)
        ])
        for role in ("mother", "wife"):
            with self.subTest(role=role):
                results = self.client.get("/lookup/", {"role": role, "q": "امنه"}).json()["results"]
                self.assertSetEqual({r["id"] for r in results}, {p.pk for p in women})

    def test_lookup_boundaries(self):
        def ids(role, **query):
            data = self.client.get("/lookup/", {"role":role, **query}).json()
            return {r["id"] for r in data["results"]}
        self.assertSetEqual(ids("father"), set())
        self.assertSetEqual(ids("father",family_id=self.a.pk,person_id=self.old.pk),{self.other.pk})
        self.assertSetEqual(ids("father",family_id=self.a.pk,q="عَلَى"), {self.old.pk})
        self.assertSetEqual(ids("mother",q="سميره"), {self.mom.pk})
        self.assertSetEqual(ids("wife",q="سميره"), {self.mom.pk})
        self.assertNotIn(self.hidden.pk, ids("husband"))
        self.assertNotIn(self.root.pk,ids("father", family_id=self.a.pk))
        self.assertSetEqual(ids("father",family_id=self.h.pk), {self.hidden.pk})

    def test_add_child_preview_and_preserve_historical_connection(self):
        add = self.client.get("/people/add/", {"father": self.old.pk})
        self.assertEqual(add.context["form"]["father"].value(), self.old.pk)
        self.assertContains(add, self.son.name)
        self.assertContains(add, "حسن بك")
        data = self.client.get("/preview/", {"father":self.old.pk,"family":self.a.pk}).json()
        self.assertEqual(data["depth"],3)
        self.assertIn(self.son.name, data["html"])
        url = f"/people/{self.old.pk}/"
        form = self.client.get(url).context["form"]
        r = self.client.post(url, {"name":"علي", "family":self.a.pk,"father":self.root.pk,
                                   "female_flg":"False", "version":form["version"].value()})
        self.assertEqual(r.status_code,302)
        self.old.refresh_from_db()
        self.assertEqual(self.old.father_id,self.root.pk)

    def test_root_confirmation_and_signed_depth(self):
        ancestor = Person.objects.create(name="قباذ", family=self.b)
        url = f"/people/{self.root.pk}/"
        form = self.client.get(url).context["form"]
        data = {"name":self.root.name,"family":self.b.pk,"father":ancestor.pk,
                "female_flg":"False","version":form["version"].value()}
        self.assertEqual(self.client.post(url,data).status_code,200)
        self.root.refresh_from_db()
        self.assertIsNone(self.root.father_id)
        self.assertEqual(self.client.post(url,{**data,"confirm_root_father":"on"}).status_code,302)
        filtered = self.client.get("/", {"depth": 0})
        self.assertEqual([p.pk for p in filtered.context["page"]], [ancestor.pk])
        self.assertContains(filtered, '<option value="0" selected>الجيل 0</option>', html=True)
        self.assertContains(filtered, '<bdi class="level">0</bdi>', html=True)
        zero = '<output dir="auto" id="depth" for="id_father">0</output>'
        self.assertContains(self.client.get(f"/people/{ancestor.pk}/"), zero, html=True)
        above = self.client.get("/preview/", {"family": self.b.pk, "person_id": ancestor.pk}).json()
        self.assertEqual(above["depth"], 0)
        self.assertInHTML(zero, above["html"])
        child = self.client.get("/preview/", {"family": self.b.pk, "father": ancestor.pk}).json()
        self.assertEqual(child["depth"], 1)

    def test_two_tabs_reject_stale_or_missing_version_for_all_records(self):
        for url, values, field in (
            (f"/people/{self.son.pk}/", {"family":self.a.pk,"female_flg":"False","father":self.old.pk}, "name"),
            (f"/families/{self.a.pk}/", {}, "family_name"),
            (f"/marriages/{self.pair.pk}/", {"husband":self.hidden.pk,"wife":self.mom.pk},"notes"),
        ):
            with self.subTest(url=url):
                first = self.client.get(url).context["form"]["version"].value()
                self.assertTrue(first)
                saved = self.client.post(url,{**values,field:"الأحدث","version":first})
                self.assertEqual(saved.status_code,302)
                for token in (first,""):
                    conflict = self.client.post(url,{**values,field:"القديم","version":token})
                    self.assertEqual(conflict.status_code,200)
                    self.assertTrue(conflict.context["form"].errors)
                self.assertEqual(self.client.get(url).context["form"][field].value(),"الأحدث")

    def test_create_with_hijri_and_toggle_visibility(self):
        r = self.client.post("/people/add/", {"name":"غدير","family":self.a.pk,
                    "mother":self.mom.pk,"female_flg":"True","birth_hijri":"١٤٤٥"})
        self.assertEqual(r.status_code,302)
        person = Person.objects.get(name="غدير")
        self.assertEqual((person.birth_year, person.mother_id),(2024,self.mom.pk))
        url = f"/families/{self.a.pk}/visibility/"
        token = self.a.updated_at.isoformat()
        self.assertEqual(self.client.post(url,{"version":token}).status_code,302)
        self.assertNotContains(self.client.get("/"),"غدير")
        self.client.post(url,{"version":token})
        self.a.refresh_from_db()
        self.assertTrue(self.a.hidden_flg)

    def test_marriage_validation_and_hidden_family_edit(self):
        self.assertEqual(self.client.post("/marriages/add/",{"husband":self.old.pk, "wife":self.mom.pk}).status_code,302)
        for a,b in [(self.old,self.mom),(self.mom,self.old)]:
            r=self.client.post("/marriages/add/",{"husband":a.pk, "wife":b.pk})
            self.assertTrue(r.context["form"].errors)
        self.assertEqual(Marriage.objects.count(),2)
        form = self.client.get(f"/people/{self.mom.pk}/").context["form"]
        self.assertEqual(form["family"].value(),self.h.pk)
        self.assertContains(self.client.get(f"/families/{self.h.pk}/"), self.mom.name)
