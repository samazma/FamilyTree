from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from genealogy.models import Family, Marriage, Person


class LocalPasswordTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.editor = get_user_model().objects.create_user(
            username="editor", password="current", is_staff=True
        )

    def login(self, password, username="editor"):
        return self.client.post(
            reverse("admin:login"),
            {"username": username, "password": password, "next": reverse("admin:index")},
        )

    def change(self, old, new, confirmation):
        return self.client.post(
            reverse("admin:password_change"),
            {"old_password": old, "new_password1": new, "new_password2": confirmation},
        )

    def test_browser_allows_empty_password_fields(self):
        login = self.client.get(reverse("admin:login"))
        self.assertNotRegex(login.content.decode(), r'<input[^>]*name="password"[^>]*\brequired\b')
        self.client.force_login(self.editor)
        change = self.client.get(reverse("admin:password_change"))
        self.assertNotRegex(change.content.decode(), r'<input[^>]*type="password"[^>]*\brequired\b')

    def test_editor_can_clear_password_and_sign_in_with_blank_only(self):
        self.assertEqual(self.login("").status_code, 200)
        self.assertRedirects(self.login("current"), reverse("admin:index"))
        self.assertRedirects(self.change("current", "", ""), reverse("admin:password_change_done"))
        self.client.logout()
        self.assertEqual(self.login("current").status_code, 200)
        self.assertRedirects(self.login(""), reverse("admin:index"))

    def test_editor_can_set_a_password_again_from_blank(self):
        self.editor.set_password("")
        self.editor.save()
        self.client.force_login(self.editor)
        self.assertRedirects(self.change("", "1", "1"), reverse("admin:password_change_done"))
        self.client.logout()
        self.assertEqual(self.login("").status_code, 200)
        self.assertRedirects(self.login("1"), reverse("admin:index"))

    def test_blank_does_not_bypass_current_password_or_confirmation(self):
        self.client.force_login(self.editor)
        for old, new, confirmation, field in (
            ("", "", "", "old_password"),
            ("wrong", "", "", "old_password"),
            ("current", "1", "", "new_password2"),
            ("current", "", "1", "new_password2"),
        ):
            with self.subTest(old=old, new=new, confirmation=confirmation):
                response = self.change(old, new, confirmation)
                self.assertIn(field, response.context["form"].errors)
        incomplete = self.client.post(reverse("admin:password_change"), {"old_password": "current"})
        self.assertEqual(incomplete.status_code, 200)
        self.editor.refresh_from_db()
        self.assertTrue(self.editor.check_password("current"))

    def test_blank_password_does_not_grant_admin_access_to_nonstaff(self):
        get_user_model().objects.create_user(username="visitor", password="")
        response = self.login("", username="visitor")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].non_field_errors())


class LocalAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.editor = get_user_model().objects.create_user(username="editor", is_staff=True)
        cls.editor.user_permissions.set(Permission.objects.filter(content_type__app_label="genealogy"))
        cls.family = Family.objects.create(family_name="أسرة")
        cls.father = Person.objects.create(
            name="الأب", family=cls.family, female_flg=False
        )
        cls.mother = Person.objects.create(
            name="الأم", family=cls.family, female_flg=True
        )

    def setUp(self):
        self.client.force_login(self.editor)

    def test_generation_display_follows_paternal_path_on_edit(self):
        root = self.father
        self.assertEqual(root.pk, 1)
        parent = Person.objects.create(name="ابن", family=self.family, father=root)
        person = Person.objects.create(name="حفيد", family=self.family, father=parent)

        def check_display(record, number):
            url = reverse("admin:genealogy_person_change", args=[record.pk])
            response = self.client.get(url)
            self.assertContains(response, "الجيل")
            self.assertRegex(response.content.decode(), rf'<output\b[^>]*>{number}</output>')

        check_display(root, 1)
        check_display(person, 3)
        url = reverse("admin:genealogy_person_change", args=[person.pk])
        data = {"name": person.name, "family": self.family.pk, "female_flg": "False"}
        for father, expected in ((root.pk, 2), ("", "غير محدد")):
            person.refresh_from_db()
            response = self.client.post(url, {
                **data, "father": father, "generation_display": "99",
                "version": person.updated_at.isoformat(),
            })
            self.assertEqual(response.status_code, 302)
            check_display(person, expected)

    def test_generation_preview_for_father_selection(self):
        url = reverse("admin:genealogy_person_generation")
        parent = Person.objects.create(name="ابن", family=self.family, father=self.father)
        other = Person.objects.create(name="فرع آخر", family=self.family)
        for father, expected in ((self.father.pk, 2), (parent.pk, 3), (other.pk, None), ("", None)):
            with self.subTest(father=father):
                response = self.client.get(url, {"father": father})
                self.assertEqual(response.json(), {"generation": expected})
        self.client.logout()
        self.assertEqual(self.client.get(url, {"father": parent.pk}).status_code, 302)

    def test_family_is_visible_by_default_and_hidden_families_remain_editable(self):
        self.client.post(reverse("admin:genealogy_family_add"), {"family_name": "جديدة"})
        self.assertFalse(Family.objects.get(family_name="جديدة").hidden_flg)
        Family.objects.create(family_name="محجوبة", hidden_flg=True)
        response = self.client.get(reverse("admin:genealogy_family_changelist"))
        self.assertContains(response, "محجوبة")

    def test_people_sidebar_only_offers_visible_families(self):
        url = reverse("admin:genealogy_person_changelist")
        other = Family.objects.create(family_name="أسرة أخرى", hidden_flg=True)
        person = Person.objects.create(name="شخص سابق", family=other)
        response = self.client.get(url)
        self.assertContains(response, f'href="?family__row_id__exact={self.family.pk}"')
        self.assertNotContains(response, f'href="?family__row_id__exact={other.pk}"')
        self.assertNotContains(response, person.name)

        other.hidden_flg = False
        other.save()
        self.assertContains(self.client.get(url), f'href="?family__row_id__exact={other.pk}"')
        filtered = self.client.get(url, {"family__row_id__exact": other.pk})
        self.assertEqual(list(filtered.context["cl"].result_list), [person])
        self.assertContains(self.client.get(url), person.name)

    def test_people_list_search_and_totals_exclude_hidden_families(self):
        url = reverse("admin:genealogy_person_changelist")
        hidden = Family.objects.create(family_name="محجوبة", hidden_flg=True)
        person = Person.objects.create(name="مخفي", family=hidden, female_flg=False)
        for params, count in (
            ({}, 2),
            ({"q": person.name}, 0),
            ({"family__row_id__exact": hidden.pk}, 0),
            ({"female_flg__exact": "0", "_facets": "1"}, 1),
        ):
            with self.subTest(params=params):
                response = self.client.get(url, params)
                self.assertNotContains(response, reverse("admin:genealogy_person_change", args=[person.pk]))
                self.assertEqual(response.context["cl"].result_count, count)
                self.assertEqual(response.context["cl"].full_result_count, 2)

        self.family.hidden_flg = True
        self.family.save()
        self.assertEqual(self.client.get(url).context["cl"].result_count, 0)

    def test_people_list_does_not_display_a_hidden_father_beside_a_visible_child(self):
        other = Family.objects.create(family_name="محجوبة", hidden_flg=True)
        parent = Person.objects.create(name="والد مخفي", family=other)
        child = Person.objects.create(name="ابن ظاهر", family=self.family, father=parent)
        response = self.client.get(reverse("admin:genealogy_person_changelist"))
        self.assertContains(response, child.name)
        self.assertNotContains(response, parent.name)
        result = self.client.get(reverse("admin:genealogy_person_changelist"), {"q": parent.name})
        self.assertEqual(result.context["cl"].result_count, 0)

    def test_person_choices_and_save_follow_current_family_visibility(self):
        add = reverse("admin:genealogy_person_add")
        other = Family.objects.create(family_name="عائلة أخرى")
        self.assertContains(self.client.get(add), str(other))
        other.hidden_flg = True
        other.save()
        response = self.client.get(add)
        choices = response.context["adminform"].form.fields["family"].queryset
        self.assertEqual(list(choices), [self.family])
        data = {"name": "مولود", "female_flg": "False", "family": other.pk}
        change = reverse("admin:genealogy_person_change", args=[self.father.pk])
        for url in (add, change):
            with self.subTest(url=url):
                response = self.client.post(url, data)
                self.assertIn("family", response.context["adminform"].form.errors)
        self.assertFalse(Person.objects.filter(family=other).exists())
        other.hidden_flg = False
        other.save()
        self.assertEqual(self.client.post(add, data).status_code, 302)
        self.assertTrue(Person.objects.filter(family=other).exists())

    def test_editing_a_person_can_preserve_an_existing_hidden_family(self):
        hidden = Family.objects.create(family_name="محجوبة", hidden_flg=True)
        person = Person.objects.create(name="سابق", family=hidden)
        change = reverse("admin:genealogy_person_change", args=[person.pk])
        response = self.client.get(change)
        form = response.context["adminform"].form
        self.assertIn(hidden, form.fields["family"].queryset)
        self.assertEqual(form["family"].value(), hidden.pk)
        data = {"name": "تعديل", "female_flg": "False", "family": hidden.pk,
                "version": form["version"].value()}
        self.assertEqual(self.client.post(change, data).status_code, 302)
        person.refresh_from_db()
        self.assertEqual((person.name, person.family), ("تعديل", hidden))
        data.update(family=self.family.pk, version=person.updated_at.isoformat())
        self.assertEqual(self.client.post(change, data).status_code, 302)
        person.refresh_from_db()
        self.assertEqual(person.family, self.family)

    def test_person_and_marriage_choices_have_search_and_no_popup_links(self):
        for model, roles in (("person", ("father", "mother")), ("marriage", ("husband", "wife"))):
            response = self.client.get(reverse(f"admin:genealogy_{model}_add"))
            self.assertNotContains(response, 'class="related-widget-wrapper')
            self.assertNotContains(response, 'data-popup="yes"')
            for role in roles:
                self.assertContains(response, f'id="id_{role}_search"')
                self.assertNotContains(response, f'<select name="{role}"')

    def test_empty_father_warns_but_add_and_edit_succeed(self):
        add = reverse("admin:genealogy_person_add")
        self.assertContains(self.client.get(add), "لم تحدد الأب")
        data = {"name": "مولود", "family": self.family.pk, "female_flg": "False"}
        response = self.client.post(add, data, follow=True)
        self.assertContains(response, "حُفظ السجل دون تحديد الأب")
        person = Person.objects.get(name="مولود")
        self.assertIsNone(person.father_id)
        change = reverse("admin:genealogy_person_change", args=[person.pk])
        self.client.post(change, {**data, "father": self.father.pk, "version": person.updated_at.isoformat()})
        person.refresh_from_db()
        self.assertEqual(person.father_id, self.father.pk)
        response = self.client.post(change, {**data, "version": person.updated_at.isoformat()}, follow=True)
        self.assertContains(response, "حُفظ السجل دون تحديد الأب")
        person.refresh_from_db()
        self.assertIsNone(person.father_id)

    def test_admin_rejects_a_stale_or_missing_version_for_each_record_type(self):
        marriage = Marriage.objects.create(husband=self.father, wife=self.mother)
        for obj, data, field in (
            (self.family, {"family_name": "جديد"}, "family_name"),
            (self.mother, {"name": "جديد", "female_flg": "True", "family": self.family.pk}, "name"),
            (marriage, {"husband": self.father.pk, "wife": self.mother.pk, "notes": "جديد"}, "notes"),
        ):
            with self.subTest(model=obj._meta.model_name):
                url = reverse(f"admin:genealogy_{obj._meta.model_name}_change", args=[obj.pk])
                response = self.client.get(url)
                self.assertContains(response, 'name="version"')
                version = response.context["adminform"].form["version"].value()
                self.assertEqual(version, obj.updated_at.isoformat())
                self.assertEqual(self.client.post(url, {**data, "version": version}).status_code, 302)
                for token in (version, ""):
                    response = self.client.post(url, {**data, field: "قديم", "version": token})
                    self.assertContains(response, "حدّث الصفحة")
                    obj.refresh_from_db()
                    self.assertEqual(getattr(obj, field), "جديد")

    def test_admin_normalizes_every_search(self):
        Marriage.objects.create(husband=self.father, wife=self.mother)
        for model, query, count in (("family", "اسره", 1), ("person", "اسره", 2), ("marriage", "الاب", 1)):
            response = self.client.get(reverse(f"admin:genealogy_{model}_changelist"), {"q": query})
            self.assertEqual(response.context["cl"].result_count, count)

    def test_root_change_requires_confirmation_then_preserves_signed_depth(self):
        ancestor = Person.objects.create(name="والد", family=self.family)
        url = reverse("admin:genealogy_person_change", args=[self.father.pk])
        data = {
            "name": self.father.name, "family": self.family.pk, "female_flg": "False",
            "father": ancestor.pk, "version": self.father.updated_at.isoformat(),
        }
        response = self.client.post(url, data)
        self.assertContains(response, "أؤكد")
        self.father.refresh_from_db()
        self.assertIsNone(self.father.father_id)
        self.assertEqual(self.client.post(url, {**data, "confirm_root_father": "on"}).status_code, 302)
        self.father.refresh_from_db()
        self.assertEqual(self.father.father_id, ancestor.pk)
        parent_page = self.client.get(reverse("admin:genealogy_person_change", args=[ancestor.pk]))
        self.assertRegex(parent_page.content.decode(), r'<output\b[^>]*>0</output>')
        response = self.client.post(url, {**data, "version": self.father.updated_at.isoformat()})
        self.assertEqual(response.status_code, 302)
        self.father.refresh_from_db()
        response = self.client.post(url, {**data, "father": "", "version": self.father.updated_at.isoformat()})
        self.assertContains(response, "أؤكد")

    def test_choices_exclude_wrong_roles_self_and_descendants_through_both_parents(self):
        daughter = Person.objects.create(
            name="ابنة", family=self.family, father=self.father, female_flg=True
        )
        Person.objects.create(
            name="حفيد", family=self.family, mother=daughter, female_flg=False
        )
        change = reverse("admin:genealogy_person_change", args=[self.father.pk])
        fields = self.client.get(change).context["adminform"].form.fields
        self.assertFalse(fields["father"].queryset.exists())
        self.assertEqual(list(fields["mother"].queryset), [self.mother])
        marriage = self.client.get(reverse("admin:genealogy_marriage_add"))
        choices = marriage.context["adminform"].form.fields
        self.assertFalse(choices["husband"].queryset.filter(female_flg=True).exists())
        self.assertFalse(choices["wife"].queryset.filter(female_flg=False).exists())

    def test_year_preview_is_local_to_the_editor_and_rejects_invalid_input(self):
        url = reverse("admin:genealogy_person_convert_year")
        self.assertEqual(self.client.get(url, {"year": "١٤٤٥"}).json(), {"year": 2024})
        for value in ("", "11؟؟", "0", "99999"):
            with self.subTest(value=value):
                self.assertEqual(self.client.get(url, {"year": value}).status_code, 400)
        self.client.logout()
        self.assertEqual(self.client.get(url, {"year": "1445"}).status_code, 302)

    def test_form_converts_both_years_without_javascript(self):
        url = reverse("admin:genealogy_person_add")
        data = {
            "name": "مثال",
            "family": self.family.pk,
            "female_flg": "True",
            "father": self.father.pk,
            "birth_hijri": "١٤٠٠",
            "death_hijri": "1445",
        }
        response = self.client.post(url, {**data, "birth_hijri": "11؟؟"})
        self.assertIn("birth_hijri", response.context["adminform"].form.errors)
        self.assertFalse(Person.objects.filter(name="مثال").exists())
        self.assertEqual(self.client.post(url, data).status_code, 302)
        person = Person.objects.get(name="مثال")
        self.assertEqual((person.birth_year, person.death_year), (1980, 2024))
