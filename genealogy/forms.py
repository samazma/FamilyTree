from django import forms
from django.db.models import Q
from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import format_html

from .kinship import ROOT_ID
from .models import Family, Marriage, Person
from .search import identifier, person_label, role_candidates
from .years import migration_year


class VersionedForm(forms.ModelForm):
    # Keep auto_now non-editable. The form submits its exact original timestamp.
    version = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance._state.adding:
            self.initial["version"] = self.instance.updated_at.isoformat()

    def clean(self):
        data = super().clean()
        if not self.instance._state.adding:
            # Both UIs validate and save inside one SQLite IMMEDIATE transaction.
            current = type(self.instance).objects.filter(pk=self.instance.pk).values_list(
                "updated_at", flat=True
            ).first()
            if not current or data.get("version") != current.isoformat():
                raise forms.ValidationError(
                    "تغيّر هذا السجل منذ فتحه. لم يُحفظ تعديلك. حدّث الصفحة ثم راجع التعديل.",
                    code="stale_record",
                )
        return data


class FamilyForm(VersionedForm):
    class Meta:
        model = Family
        fields = "__all__"


class PersonPicker(forms.Widget):
    template_name = "genealogy/widgets/person_picker.html"

    class Media:
        css = {"all": (static("genealogy/people_picker.css"),)}
        js = (static("genealogy/person.js") + "?v=4",)

    def __init__(self, role, label, person_id, selected):
        super().__init__()
        self.role = role
        self.label = label
        self.person_id = person_id
        self.selected = selected

    def id_for_label(self, id_):
        return f"{id_}_search" if id_ else ""

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["widget"].update(
            role=self.role, label=self.label, person_id=self.person_id,
            lookup_url=reverse("local:lookup"), describedby=(attrs or {}).get("aria-describedby"),
            value=self.selected.pk if self.selected else "",
            selected=person_label(
                self.selected, hide_hidden_fathers=self.role in ("father", "husband")
            ) if self.selected else "",
        )
        return context


def _picker(form, role, *, family_id=None, person_id=None, keep_id=None):
    field = form.fields[role]
    choices = role_candidates(role, family_id=family_id, person_id=person_id)
    # A historical relationship may be retained but is never a new lookup candidate.
    if keep_id is not None:
        choices = choices | Person.objects.filter(pk=keep_id, female_flg=False)
    field.queryset = choices.select_related("family", "father__family")
    value = identifier(form[role].value())
    selected = field.queryset.filter(pk=value).first() if value else None
    field.widget = PersonPicker(role, field.label, person_id, selected)


def hijri_field(label):
    return forms.CharField(
        label=label,
        required=False,
        max_length=4,
        widget=forms.TextInput(attrs={"inputmode": "numeric", "dir": "ltr", "size": 6}),
    )


class ExplicitURLField(forms.CharField):
    # Pass the original scheme to Person's validators. forms.URLField adds one if missing.
    widget = forms.URLInput


class PersonForm(VersionedForm):
    links_help_text = (
        "تظهر هذه الروابط على الموقع العام إذا كانت العائلة ظاهرة. "
        "استخدم HTTPS عند إضافة رابط ويكيبيديا أو السيرة."
    )
    female_flg = forms.TypedChoiceField(
        label="الجنس",
        choices=(("False", "ذكر"), ("True", "أنثى")),
        coerce=lambda value: value == "True",
        widget=forms.RadioSelect,
    )
    show_hidden = forms.BooleanField(label="إظهار العائلات المخفية", required=False)
    confirm_root_father = forms.BooleanField(
        label="أؤكد تغيير أب حسن بك، مرجع الجيل الأول", required=False,
    )
    birth_hijri = hijri_field("سنة الميلاد بالهجري")
    death_hijri = hijri_field("سنة الوفاة بالهجري")

    class Meta:
        model = Person
        fields = "__all__"
        field_classes = {"wikipedia_url": ExplicitURLField, "bio_url": ExplicitURLField}
        labels = {"birth_year": "سنة الميلاد بالميلادي", "death_year": "سنة الوفاة بالميلادي"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        pk = self.instance.pk
        if pk != ROOT_ID:
            self.fields.pop("confirm_root_father", None)
        self._set_family_choices()
        family_id = identifier(self["family"].value())
        keep_father = self.instance.father_id if family_id == self.instance.family_id else None
        _picker(self, "father", person_id=pk, family_id=family_id, keep_id=keep_father)
        _picker(self, "mother", person_id=pk)
        father = self["father"]
        father.help_text = format_html(
            '<strong role="status" id="father-warning" {}>'
            "تنبيه: لم تحدد الأب. يمكنك حفظ السجل وإكمال النسب لاحقًا.</strong>",
            "hidden" if self.fields["father"].widget.selected else "",
        )
        for event in ("birth", "death"):
            self.fields[f"{event}_hijri"].widget.attrs["data-convert-url"] = reverse(
                "admin:genealogy_person_convert_year"
            )

    def _set_family_choices(self):
        toggle = self.fields["show_hidden"]
        toggle.widget.attrs["data-hidden-url"] = reverse("admin:genealogy_person_hidden_families")
        current = self.instance.family_id
        choices = Family.objects.order_by("family_name", "row_id")
        if not toggle.to_python(self["show_hidden"].value()):
            choices = choices.filter(Q(hidden_flg=False) | Q(pk=current))
        else:
            hidden = choices.filter(hidden_flg=True).exclude(pk=current).values_list("pk", flat=True)
            toggle.widget.attrs["data-extra-ids"] = ",".join(map(str, hidden))
        field = self.fields["family"]
        field.widget = forms.Select()
        field.widget.is_required = True
        field.queryset = choices
        field.empty_label = "اختر العائلة"
        field.error_messages["invalid_choice"] = "العائلة غير متاحة. راجع خيار إظهار العائلات المخفية."

    def clean(self):
        data = super().clean()
        if self.instance.pk == ROOT_ID and "father" in data:
            new_id = data["father"].pk if data["father"] else None
            if new_id != self.instance.father_id and not data.get("confirm_root_father"):
                self.add_error(
                    "confirm_root_father",
                    "سيغيّر هذا الاختيار نسب حسن بك. أكّد التغيير قبل الحفظ.",
                )
        for event in ("birth", "death"):
            source = f"{event}_hijri"
            if data.get(source):
                try:
                    data[f"{event}_year"] = migration_year(None, data[source])
                except ValueError as exc:
                    self.add_error(source, str(exc))
        return data


class MarriageForm(VersionedForm):
    class Meta:
        model = Marriage
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _picker(self, "husband", keep_id=self.instance.husband_id)
        _picker(self, "wife")
