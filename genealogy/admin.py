from django.contrib import admin, messages
from django.contrib.auth.models import Group, User
from django.http import JsonResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.views.decorators.http import require_GET

from .forms import FamilyForm, MarriageForm, PersonForm
from .kinship import ROOT_ID, generation
from .models import Family, Marriage, Person
from .search import search_families, search_marriages, search_people
from .years import migration_year


admin.site.site_header = "شجرة عائلة العظمة"
admin.site.site_title = "شجرة عائلة العظمة"
admin.site.index_title = "إدارة بيانات العائلة"
admin.site.site_url = None
for model in (User, Group):
    if admin.site.is_registered(model):
        admin.site.unregister(model)


@require_GET
def convert_year(request):
    try:
        year = migration_year(None, request.GET.get("year"))
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    if year is None:
        return JsonResponse({"error": "أدخل السنة الهجرية."}, status=400)
    return JsonResponse({"year": year})


def _edited_generation(person_id, father_id):
    fathers = dict(Person.objects.values_list("pk", "father_id"))
    if person_id in fathers:
        # The edited person may themselves be above the anchor.
        fathers[person_id] = father_id
        return generation(person_id, fathers)
    parent_generation = generation(father_id, fathers)
    return parent_generation + 1 if parent_generation is not None else None


@require_GET
def preview_generation(request):
    try:
        father_id = int(request.GET["father"]) if request.GET.get("father") else None
        person_id = int(request.GET["person_id"]) if request.GET.get("person_id") else None
        number = _edited_generation(person_id, father_id)
    except ValueError:
        return JsonResponse({"error": "تعذّر تحديد الجيل."}, status=400)
    return JsonResponse({"generation": number})


@require_GET
def hidden_families(request):
    rows = Family.objects.filter(hidden_flg=True).order_by("family_name", "row_id")
    return JsonResponse({"results": [{"id": f.pk, "label": str(f)} for f in rows]})


@admin.register(Family)
class FamilyAdmin(admin.ModelAdmin):
    form = FamilyForm
    list_display = ("family_name", "row_id", "hidden_flg", "updated_at")
    list_filter = ("hidden_flg",)
    search_fields = ("family_name", "=row_id")
    ordering = ("family_name",)
    readonly_fields = ("created_at", "updated_at")

    def get_search_results(self, request, queryset, search_term):
        return search_families(queryset, search_term), False


class VisibleFamilyFilter(admin.RelatedFieldListFilter):
    def field_choices(self, field, request, model_admin):
        return field.get_choices(
            include_blank=False,
            limit_choices_to={"hidden_flg": False},
            ordering=self.field_admin_ordering(field, request, model_admin),
        )

    def has_output(self):
        return bool(self.lookup_choices)


class PrivateNoteFilter(admin.SimpleListFilter):
    title = "الملاحظات الخاصة"
    parameter_name = "has_private_note"

    def lookups(self, request, model_admin):
        return (("1", "مع ملاحظة خاصة"),)

    def queryset(self, request, queryset):
        if self.value() == "1":
            return queryset.exclude(private_note="")
        return queryset


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    form = PersonForm
    list_display = ("name", "row_id", "family", "visible_father", "gender", "birth_year", "death_year")
    list_select_related = ("family", "father__family")
    list_filter = (("family", VisibleFamilyFilter), "female_flg", PrivateNoteFilter)
    search_fields = ("name", "father__name", "family__family_name", "=row_id")
    ordering = ("name", "row_id")
    readonly_fields = ("generation_display", "created_at", "updated_at")
    fieldsets = (
        (None, {"fields": (
            "version", "name", "family", "show_hidden", "female_flg",
            ("father", "generation_display"), "mother", "sibling_order",
        )}),
        (
            "الميلاد والوفاة",
            {
                "description": (
                    "أدخل السنة الميلادية مباشرة أو اكتب السنة الهجرية ليُملأ الحقل الميلادي "
                    "بحسب ١ رجب. تُحفظ السنة الميلادية فقط."
                ),
                "fields": (("birth_year", "birth_hijri"), ("death_year", "death_hijri")),
            },
        ),
        (
            "الروابط العامة",
            {
                "description": PersonForm.links_help_text,
                "fields": ("wikipedia_url", "bio_url", "facebook_url", "linkedin_url"),
            },
        ),
        ("الملاحظات", {"fields": ("note", "private_note")}),
        (
            "بيانات محلية",
            {
                "classes": ("collapse",),
                "fields": ("country", "city", "email_address", "home_phone", "mobile_phone", "photo"),
            },
        ),
        ("التسجيل", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is not None and obj.pk == ROOT_ID:
            title, settings = fieldsets[0]
            fields = list(settings["fields"])
            fields.insert(fields.index("mother"), "confirm_root_father")
            return ((title, {**settings, "fields": fields}), *fieldsets[1:])
        return fieldsets

    def get_search_results(self, request, queryset, search_term):
        return search_people(queryset, search_term), False

    def get_queryset(self, request):
        people = super().get_queryset(request)
        # Keep direct editing of legacy records separate from the list and its counts.
        if request.resolver_match and "object_id" in request.resolver_match.kwargs:
            return people
        return people.filter(family__hidden_flg=False)

    @admin.display(description="الأب", ordering="father")
    def visible_father(self, obj):
        if obj.father_id and not obj.father.family.hidden_flg:
            return obj.father
        return None

    @admin.display(description="الجنس", ordering="female_flg")
    def gender(self, obj):
        return "أنثى" if obj.female_flg else "ذكر"

    @admin.display(description="الجيل")
    def generation_display(self, obj):
        number = _edited_generation(obj.pk, obj.father_id)
        return format_html(
            '<output id="person-generation" for="id_father" data-preview-url="{}" data-person-id="{}">{}</output>',
            reverse("admin:genealogy_person_generation"), obj.pk or "",
            number if number is not None else "غير محدد",
        )

    def get_urls(self):
        return [
            path(
                "hidden-families/",
                self.admin_site.admin_view(hidden_families),
                name="genealogy_person_hidden_families",
            ),
            path(
                "generation/",
                self.admin_site.admin_view(preview_generation),
                name="genealogy_person_generation",
            ),
            path(
                "convert-year/",
                self.admin_site.admin_view(convert_year),
                name="genealogy_person_convert_year",
            ),
            *super().get_urls(),
        ]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.father_id is None:
            self.message_user(
                request, "تنبيه: حُفظ السجل دون تحديد الأب.", level=messages.WARNING
            )


@admin.register(Marriage)
class MarriageAdmin(admin.ModelAdmin):
    form = MarriageForm
    list_display = ("row_id", "husband", "wife", "updated_at")
    list_select_related = ("husband", "wife")
    search_fields = ("husband__name", "wife__name", "=row_id")
    readonly_fields = ("created_at", "updated_at")

    def get_search_results(self, request, queryset, search_term):
        return search_marriages(queryset, search_term), False
