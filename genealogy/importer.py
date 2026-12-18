"""One-time conversion of a read-only Access snapshot into the tree tables."""
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from unicodedata import category

from django.core.exceptions import ValidationError
from django.db import connection, transaction

from .models import Family, Marriage, Person
from .years import migration_year


@dataclass
class Snapshot:
    raw: dict
    families: list[Family]
    people: list[Person]
    marriages: list[Marriage]


def plain_family_name(name):
    return "".join(c for c in name.strip() if category(c) != "Mn" and c != "ـ")


def _year(row, event, warnings):
    try:
        return migration_year(row[event], row[event + "_AH"])
    except ValueError as exc:
        recorded = "" if row[event] is None else str(row[event]).strip()
        field = event if recorded else event + "_AH"
        warnings.append(f"الشخص {row['ROW_ID']}، الحقل {field}، القيمة «{row[field]}». {exc} تُركت فارغة.")
        return None


def _check_fields(instance, key, errors):
    # All foreign keys are checked against the snapshot before inserting any row.
    foreign_keys = {f.name for f in instance._meta.fields if f.is_relation}
    try:
        instance.clean_fields(exclude=foreign_keys)
    except ValidationError as exc:
        for field, reasons in exc.message_dict.items():
            message = " ".join(reasons)
            if field == "email_address":
                message += f" العنوان «{instance.email_address}». صحّحه في family.mdb ثم أعد الترحيل."
            errors.append(f"{key}، {field} — {message}")


def prepare(raw, warnings):
    errors = []
    families = [
        Family(
            row_id=row["ROW_ID"],
            family_name=row["Family_Name"],
            hidden_flg=plain_family_name(row["Family_Name"] or "") not in {"العظمة", "تركمان"},
        )
        for row in raw["Last_Name"]
    ]
    family_ids = {family.pk for family in families}
    for family in families:
        _check_fields(family, f"العائلة {family.pk}", errors)

    individuals = {}
    for row in raw["Family"]:
        person = Person(
            row_id=row["ROW_ID"],
            name=row["Name"],
            family_id=row["Family_ID"],
            father_id=row["Parent_ID"] or None,
            mother_id=row["Mother_ID"],
            female_flg=row["Female"],
            sibling_order=row["Order"],
            birth_year=_year(row, "Birth", warnings),
            death_year=_year(row, "Death", warnings),
            country=row["Country"] or "",
            city=row["City"] or "",
            note=row["Note"] or "",
            email_address=row["EmailAddress"] or "",
            home_phone=row["HomePhone"] or "",
            mobile_phone=row["MobilePhone"] or "",
            photo=row["Photo"] or "",
        )
        if person.family_id not in family_ids:
            errors.append(f"الشخص {person.pk} يشير إلى عائلة مفقودة ({person.family_id}).")
        _check_fields(person, f"الشخص {person.pk}", errors)
        individuals[person.pk] = person

    if len(individuals) != len(raw["Family"]) or len(family_ids) != len(families):
        errors.append("تكرّر معرّف عائلة أو شخص في المصدر.")
    if None in individuals or None in family_ids or 0 in individuals:
        errors.append("معرّف أساسي مفقود أو معرّف شخص يساوي صفرًا.")

    def check_role(key, person_id, female, role):
        linked = individuals.get(person_id)
        if linked is None:
            errors.append(f"{key} يشير إلى {role} غير موجود ({person_id}).")
        elif linked.female_flg != female:
            errors.append(f"{key}، تعارض الجنس مع دور {role} للسجل {person_id}.")

    order = TopologicalSorter()
    for person in individuals.values():
        key = f"الشخص {person.pk}"
        if person.father_id is not None:
            check_role(key, person.father_id, False, "الأب")
        if person.mother_id is not None:
            check_role(key, person.mother_id, True, "الأم")
        parents = [p for p in (person.father_id, person.mother_id) if p is not None]
        order.add(person.pk, *parents)

    marriages = []
    pairs = set()
    for row in raw["Marriage"]:
        pair = row["Husband_ID"], row["Wife_ID"]
        key = f"الزواج {pair}"
        check_role(key, pair[0], False, "الزوج")
        check_role(key, pair[1], True, "الزوجة")
        if pair in pairs:
            errors.append(f"تكرّر {key}.")
        pairs.add(pair)
        marriages.append(Marriage(husband_id=pair[0], wife_id=pair[1], notes=row["Notes"] or ""))

    try:
        sorted_ids = list(order.static_order())
    except CycleError as exc:
        errors.append(f"دورة في روابط الوالدين {exc.args[1]}.")
    if errors:
        raise ValidationError(errors)
    return Snapshot(raw, families, [individuals[pk] for pk in sorted_ids], marriages)


def reconcile(raw):
    """Compare the stored values with the original DAO rows, independently of model construction."""
    differences = []

    def compare(model, stored, key, expected):
        record = stored.pop(key, None)
        if record is None:
            differences.append(f"{model} {key} مفقود في SQLite.")
            return
        for field, value in expected.items():
            if getattr(record, field) != value:
                differences.append(f"{model} {key}، اختلاف في الحقل {field}.")

    families = Family.objects.in_bulk()
    people = Person.objects.in_bulk()
    marriages = {(m.husband_id, m.wife_id): m for m in Marriage.objects.all()}
    for row in raw["Last_Name"]:
        compare("Family", families, row["ROW_ID"], {
            "family_name": row["Family_Name"],
            "hidden_flg": plain_family_name(row["Family_Name"]) not in {"العظمة", "تركمان"},
        })
    text_fields = {
        "country": "Country", "city": "City", "note": "Note", "email_address": "EmailAddress",
        "home_phone": "HomePhone", "mobile_phone": "MobilePhone", "photo": "Photo",
    }
    for row in raw["Family"]:
        expected = {key: row[field] or "" for key, field in text_fields.items()}
        expected.update(
            name=row["Name"], family_id=row["Family_ID"], female_flg=row["Female"],
            father_id=None if row["Parent_ID"] == 0 else row["Parent_ID"],
            mother_id=row["Mother_ID"], sibling_order=row["Order"],
            facebook_url="", linkedin_url="",
        )
        for event in ("Birth", "Death"):
            try:
                value = migration_year(row[event], row[event + "_AH"])
            except ValueError:
                value = None
            expected[event.lower() + "_year"] = value
        compare("Person", people, row["ROW_ID"], expected)
    for row in raw["Marriage"]:
        key = (row["Husband_ID"], row["Wife_ID"])
        compare("Marriage", marriages, key, {"notes": row["Notes"] or ""})
    for label, extra in (("Family", families), ("Person", people), ("Marriage", marriages)):
        differences.extend(f"{label} {key} زائد في SQLite." for key in extra)
    if differences:
        raise ValidationError(differences)


def _sequence(model):
    highest = model.objects.order_by("-pk").values_list("pk", flat=True).first()
    if highest is not None:
        name = model._meta.db_table
        with connection.cursor() as cursor:
            cursor.execute("UPDATE sqlite_sequence SET seq = %s WHERE name = %s", [highest, name])
            cursor.execute("SELECT seq FROM sqlite_sequence WHERE name = %s", [name])
            if cursor.fetchone() != (highest,):
                raise ValidationError(f"تعذّر ضبط الترقيم في {name}.")
    return highest


def require_empty():
    if any(model.objects.exists() for model in (Family, Person, Marriage)):
        raise ValidationError("تحتوي جداول الشجرة على بيانات. يُسمح بالترحيل مرة واحدة إلى جداول فارغة.")


@transaction.atomic
def import_snapshot(snapshot):
    require_empty()
    tables = (
        (Family, snapshot.families),
        (Person, snapshot.people),
        (Marriage, snapshot.marriages),
    )
    for model, records in tables:
        model.objects.bulk_create(records)
    connection.check_constraints()
    reconcile(snapshot.raw)
    results = []
    for model, records in tables:
        highest = _sequence(model)
        results.append((model.__name__, len(records), model.objects.count(), highest))
    return results
