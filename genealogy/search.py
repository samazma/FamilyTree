"""Shared Python search keys and selectable relationships for the local editors."""

import unicodedata

from django.db.models import Case, When

from .models import Person, descendant_ids


_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ـ": None})


def normalize(text):
    text = unicodedata.normalize("NFC", "" if text is None else str(text)).translate(_FOLD)
    letters = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return " ".join(letters.casefold().split())


def identifier(value):
    """Parse a form or URL identifier within SQLite's positive row-id range."""
    text = str(value)
    if text.isdecimal() and len(text) <= 19:
        number = int(text)
        if 0 < number < 2**63:
            return number
    return None


def _search(qs, query, *fields):
    key = normalize(query)
    if not key:
        return qs
    if key.isdecimal():
        return qs.filter(pk=identifier(key))
    terms = key.split()
    matches = []
    for pk, *values in qs.values_list("pk", *fields).iterator():
        name = normalize(" ".join(value for value in values if value))
        if all(term == str(pk) or term in name for term in terms):
            matches.append(pk)
    return qs.filter(pk__in=matches)


def search_people(qs, query, *, hide_hidden_fathers=True):
    """Search within the given scope, e.g. visible people or eligible mothers."""
    father = "father__name"
    if hide_hidden_fathers:
        father = Case(When(father__family__hidden_flg=False, then=father))
    return _search(qs, query, "name", "family__family_name", father)


def search_families(qs, query):
    return _search(qs, query, "family_name")


def search_candidates(qs, query):
    """In a relationship picker match the person's own name or identifier."""
    return _search(qs, query, "name")


def search_marriages(qs, query):
    return _search(
        qs, query, "husband__name", "husband__family__family_name",
        "wife__name", "wife__family__family_name",
    )


def person_label(person, *, hide_hidden_fathers=False):
    father = person.father
    show_father = father and (not hide_hidden_fathers or not father.family.hidden_flg)
    detail = f"، الأب {father.name}" if show_father else ""
    return f"{person.name} {person.family.family_name}{detail} (رقم {person.pk})"


def role_candidates(role, *, family_id=None, person_id=None):
    """Choices for a new link. Forms separately preserve an unchanged legacy link."""
    qs = Person.objects.select_related("family", "father__family").order_by("name", "row_id")
    if role not in ("father", "mother", "husband", "wife"):
        return qs.none()
    qs = qs.filter(female_flg=role in ("mother", "wife"))
    if role == "husband":
        return qs.filter(family__hidden_flg=False)
    if role == "father":
        selected = identifier(family_id)
        if selected is None:
            return qs.none()
        qs = qs.filter(family_id=selected)
    if role in ("father", "mother") and person_id not in (None, ""):
        pk = identifier(person_id)
        if pk is None:
            return qs.none()
        qs = qs.exclude(pk__in={pk, *descendant_ids(pk)})
    return qs
