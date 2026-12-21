"""Local editor. Lists are scoped to visible families, record forms keep historic links."""
from contextlib import nullcontext
from functools import wraps

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .forms import FamilyForm, MarriageForm, PersonForm
from .kinship import depths, generation, lineage
from .models import Family, Marriage, Person
from .search import (
    identifier, person_label, role_candidates, search_candidates,
    search_families, search_marriages, search_people,
)


def editor(permission):
    def decorate(view):
        @never_cache
        @staff_member_required(login_url="local:login")
        @wraps(view)
        def checked(request, *args, **kwargs):
            if not request.user.has_perm("genealogy." + permission):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return checked
    return decorate


def page_context(request, qs, section, title, **context):
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    return {
        "section": section, "title": title, "page": page,
        "numbers": page.paginator.get_elided_page_range(page.number, on_each_side=1, on_ends=1),
        "query": request.GET.get("q", "").strip(), **context,
    }


@editor("view_person")
@require_GET
def people(request):
    levels = depths(dict(Person.objects.values_list("pk", "father_id")))
    rows = Person.objects.filter(family__hidden_flg=False).select_related("family", "father__family")
    family = request.GET.get("family", "")
    depth = request.GET.get("depth", "")
    has_private_note = request.GET.get("has_private_note") == "1"
    if family:
        rows = rows.filter(family_id=identifier(family))
    if has_private_note:
        rows = rows.exclude(private_note="")
    available = set(levels[pk] for pk in rows.values_list("pk", flat=True) if pk in levels)
    if depth != "":
        rows = rows.filter(pk__in=[
            pk for pk, level in levels.items()
            if ("unknown" if level is None else str(level)) == depth
        ])
    rows = search_people(rows, request.GET.get("q", ""))
    rows = rows.annotate(
        n_father=Count("children_as_father", distinct=True),
        n_mother=Count("children_as_mother", distinct=True),
    ).order_by("row_id")
    context = page_context(
        request, rows, "people", "الأشخاص",
        families=Family.objects.filter(hidden_flg=False).order_by("family_name", "pk"),
        levels=sorted(available - {None}), unknown=None in available,
        family_id=identifier(family), depth=depth, has_private_note=has_private_note,
    )
    for person in context["page"]:
        person.depth = levels.get(person.pk)
        person.child_count = person.n_father + person.n_mother
    return render(request, "local/people.html", context)


@editor("view_family")
@require_GET
def families(request):
    qs = search_families(Family.objects.all(), request.GET.get("q", ""))
    qs = qs.annotate(total=Count("people")).order_by("hidden_flg", "pk")
    return render(request, "local/families.html", page_context(request, qs, "families", "العائلات"))


@editor("view_marriage")
@require_GET
def marriages(request):
    qs = Marriage.objects.select_related("husband__family", "wife__family")
    qs = search_marriages(qs, request.GET.get("q", "")).order_by("pk")
    return render(request, "local/marriages.html", page_context(request, qs, "marriages", "الزيجات"))


@editor("view_person")
@require_GET
def lookup(request):
    role = request.GET.get("role")
    family = identifier(request.GET.get("family_id"))
    current = identifier(request.GET.get("person_id"))
    qs = role_candidates(role, family_id=family, person_id=current)
    hide = role not in {"mother", "wife"}
    rows = search_candidates(qs, request.GET.get("q", ""))
    return JsonResponse({"results": [
        {"id": obj.pk, "label": person_label(obj, hide_hidden_fathers=hide)} for obj in rows
    ]})


def ordered_children(**relations):
    return Person.objects.filter(**relations).select_related("family").order_by(
        F("sibling_order").asc(nulls_last=True), "pk"
    )


def lineage_card(person_id, father_id):
    # Overlay the pending link. This also handles a record ABOVE the generation anchor.
    graph = dict(Person.objects.values_list("pk", "father_id"))
    subject = person_id if person_id is not None else 0
    graph[subject] = father_id
    level = generation(subject, graph)
    path = lineage(subject, graph)[1:]
    names = dict(Person.objects.filter(pk__in=path).values_list("pk", "name"))
    return {
        "depth": level, "line": [names[i] for i in path if i in names],
        "siblings": ordered_children(father_id=father_id) if father_id else [],
        "selected_father": father_id, "subject_id": person_id,
    }


@editor("view_person")
@require_GET
def preview(request):
    current = identifier(request.GET.get("person_id"))
    family = identifier(request.GET.get("family"))
    father = identifier(request.GET.get("father"))
    if current:
        person = get_object_or_404(Person, pk=current)
    if father:
        legacy = current and person.father_id == father and person.family_id == family
        if not legacy and not role_candidates("father", family_id=family, person_id=current).filter(pk=father).exists():
            return JsonResponse({"error": "الأب غير متاح لهذه العائلة."}, status=400)
    card = lineage_card(current, father)
    return JsonResponse({"depth": card["depth"], "html": render_to_string("local/lineage.html", card)})


# Each edit reads the current timestamp under the same SQLite write lock as the save.
@staff_member_required(login_url="local:login")
@never_cache
@require_http_methods(["GET", "POST"])
def edit(request, section, pk=None):
    form_type, noun = {
        "people": (PersonForm, "شخص"), "families": (FamilyForm, "عائلة"),
        "marriages": (MarriageForm, "زواج"),
    }[section]
    model = form_type._meta.model
    action = "change" if pk else "add"
    if not request.user.has_perm(f"genealogy.{action}_{model._meta.model_name}"):
        raise PermissionDenied
    posting = request.method == "POST"
    with transaction.atomic() if posting else nullcontext():
        obj = get_object_or_404(model, pk=pk) if pk is not None else None
        initial = {}
        if model is Person and not pk and not posting:
            father_id = identifier(request.GET.get("father"))
            if father_id:
                parent = get_object_or_404(Person, pk=father_id, female_flg=False)
                initial = {"father": parent.pk, "family": parent.family_id,
                           "show_hidden": parent.family.hidden_flg}
            elif identifier(request.GET.get("family")):
                family = get_object_or_404(Family, pk=identifier(request.GET["family"]))
                initial = {"family": family.pk, "show_hidden": family.hidden_flg}
        form = form_type(request.POST if posting else None, instance=obj, initial=initial)
        if posting and form.is_valid():
            saved = form.save()
            if model is Person and not saved.father_id:
                messages.warning(request, "حُفظ السجل دون تحديد الأب.")
            else:
                messages.success(request, "حُفظت التعديلات." if pk else "أُضيف السجل.")
            return redirect("local:" + section)

    context = {
        "form": form, "obj": obj, "section": section,
        "title": ("تعديل " if pk else "إضافة ") + noun,
        "list_url": reverse("local:" + section),
    }
    if model is Person:
        selected = form.fields["father"].widget.selected
        context.update(lineage_card(pk, selected.pk if selected else None))
        if pk:
            context["children"] = ordered_children(mother_id=pk) if obj.female_flg else ordered_children(father_id=pk)
    elif model is Family and pk:
        context["members"] = obj.people.select_related("father").order_by("name", "pk")
    return render(request, "local/edit.html", context)


@editor("change_family")
@require_POST
def visibility(request, pk):
    with transaction.atomic():
        family = get_object_or_404(Family, pk=pk)
        if request.POST.get("version") != family.updated_at.isoformat():
            messages.error(request, "تغيّرت العائلة منذ فتح الصفحة. حدّث الصفحة وراجع الحالة.")
        else:
            family.hidden_flg = not family.hidden_flg
            family.save(update_fields=["hidden_flg"])
            verb = "أُخفيت" if family.hidden_flg else "أُظهرت"
            messages.success(request, f"{verb} عائلة {family.family_name}.")
    return redirect("local:families")
