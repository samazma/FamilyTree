"""Local review of validated Access rows and their prepared Django records."""

from collections import Counter, defaultdict

from .importer import plain_family_name
from .kinship import generation, lineage
from .years import hijri_year_span, migration_year


def _ids(values):
    """Keep every identifier, compressing consecutive runs in long lists."""
    ranges = []
    for number in sorted(values):
        if ranges and number == ranges[-1][1] + 1:
            ranges[-1][1] = number
        else:
            ranges.append([number, number])
    parts = [str(a) if a == b else f"{a}–{b}" for a, b in ranges]
    return "`" + ", ".join(parts) + "`" if parts else "—"


def _cell(value):
    if value is None:
        return "—"
    return " ".join(str(value).split()).replace("|", r"\|")


def _turkman_review(families, people, fathers, depths, generations):
    family_ids = {f.pk for f in families if plain_family_name(f.family_name) == "تركمان"}

    members = [p for p in people if p.family_id in family_ids]
    connected = sum(generations[p.pk] is not None for p in members)
    lines = [
        "## مراجعة تركمان",
        "",
        f"عدد أفراد تركمان المتصلين بحسن بك عبر الأبوة هو {connected} من أصل {len(members)}. "
        "يبدأ كل مسار بالشخص نفسه وينتهي بالجذر أو بآخر أب معلوم.",
        "",
        "| المعرّف | الاسم | الأب | مسار المعرّفات | العمق القديم | الجيل المحسوب | المراجعة |",
        "|---|---|---|---|---|---|---|",
    ]
    for person in members:
        path = lineage(person.pk, fathers)
        old = depths[person.pk]
        current = generations[person.pk]
        if current is None:
            status = f"ينقطع عند {path[-1]}"
        elif old is None:
            status = "العمق القديم فارغ"
        elif current != old:
            status = "اختلاف في العمق"
        else:
            status = "مطابق"
        route = " → ".join(map(str, path))
        lines.append(
            f"| {person.pk} | {_cell(person.name)} | {_cell(person.father_id)} | "
            f"`{route}` | {_cell(old)} | {_cell(current)} | {status} |"
        )
    return lines


def _year_review(rows, people):
    converted = []
    uncertain = []
    conflicts = []
    for person in people:
        row = rows[person.pk]
        for field, label, stored in (
            ("Birth", "الميلاد", person.birth_year),
            ("Death", "الوفاة", person.death_year),
        ):
            hijri = row.get(field + "_AH")
            if hijri is None or not str(hijri).strip():
                continue
            try:
                migration_year(None, hijri)
            except ValueError:
                action = "بقيت السنة فارغة" if stored is None else f"اعتُمد الميلادي {stored}"
                uncertain.append(f"{person.pk} ({label}، `{_cell(hijri)}`، {action})")
            else:
                gregorian = row.get(field)
                if gregorian is None or not str(gregorian).strip():
                    converted.append(f"{person.pk} ({label}، {hijri} هـ إلى {stored} م)")
                    continue
                start, end = hijri_year_span(int(hijri))
                if stored is not None and not start <= stored <= end:
                    span = str(start) if start == end else f"{start}–{end}"
                    conflicts.append(
                        f"{person.pk} ({label}، {hijri} هـ تقع في {span} م، "
                        f"اعتُمد الميلادي المسجّل {stored} م)"
                    )

    return [
        "## مراجعة السنوات",
        "",
        f"- تحويلات 1 رجب عند غياب الميلادي ({len(converted)}) — "
        + ("، ".join(converted) or "لا توجد"),
        f"- قيم هجرية تحتاج إلى مراجعة ({len(uncertain)}) — "
        + ("، ".join(uncertain) or "لا توجد"),
        f"- سنوات ميلادية خارج نطاق السنة الهجرية المقابلة ({len(conflicts)}) — "
        + ("، ".join(conflicts) or "لا توجد"),
    ]


def audit_lines(raw, families, people, marriages) -> list[str]:
    people = sorted(people, key=lambda p: p.pk)
    rows = {row["ROW_ID"]: row for row in raw["Family"]}
    depths = {key: row.get("Depth") for key, row in rows.items()}
    fathers = {p.pk: p.father_id for p in people}
    generations = {key: generation(key, fathers) for key in fathers}
    couples = {(m.husband_id, m.wife_id) for m in marriages}

    visible_families = {family.pk for family in families if not family.hidden_flg}
    visible = {p.pk for p in people if p.family_id in visible_families}
    connected = {key for key, value in generations.items() if value is not None}
    lines = [
        "## اتصال الفروع بحسن بك", "",
        f"يتصل {len(connected)} شخصًا بالجذر، ويبلغ أعلى جيل محسوب "
        f"{max((generations[k] for k in connected), default='—')}. "
        f"بلغ عدد الأشخاص في العائلات الظاهرة عند الترحيل {len(visible)}. "
        f"عدد المعرّفات التي تنتمي إلى إحدى المجموعتين دون الأخرى هو {len(visible ^ connected)}.",
        "",
        *_turkman_review(families, people, fathers, depths, generations),
    ]
    orders = defaultdict(list)
    depth_gaps = []
    unrecorded_couples = []
    chronology = []
    for p in people:
        if p.father_id is not None:
            if p.sibling_order is not None:
                orders[p.father_id, p.sibling_order].append(p.pk)
            parent_depth = depths[p.father_id]
            if parent_depth is not None and depths[p.pk] not in (None, parent_depth + 1):
                depth_gaps.append(p.pk)
            if p.mother_id is not None and (p.father_id, p.mother_id) not in couples:
                unrecorded_couples.append(p.pk)
        if p.birth_year is not None and p.death_year is not None and p.death_year < p.birth_year:
            chronology.append(p.pk)

    findings = [
        ("بلا أب مسجّل، بما فيهم الجذر إن كان بلا أب", [p.pk for p in people if p.father_id is None]),
        ("مسار أبوي لا يصل إلى حسن بك", [k for k, value in generations.items() if value is None]),
        ("عمق قديم فارغ", [k for k, value in depths.items() if value is None]),
        ("عمق قديم لا يساوي عمق الأب القديم زائد واحد", depth_gaps),
        ("عمق قديم مختلف عن الجيل المحسوب من الجذر", [
            k for k, value in generations.items() if value is not None and depths[k] not in (None, value)
        ]),
        ("ترتيب بين الإخوة فارغ", [p.pk for p in people if p.sibling_order is None]),
        ("والدان معلومان دون سجل زواج يجمعهما", unrecorded_couples),
        ("سنة الوفاة تسبق الميلاد", chronology),
    ]
    lines.extend([
        "",
        "## حالات للمراجعة في كامل الشجرة",
        "",
        "قد يرد الشخص في أكثر من صف. هذه ملاحظات على بيانات الأصل، "
        "ولا تعني فشل النقل. لم يُفترض أب أو يُنشأ زواج لاستكمال النقص. "
        "يُستخدم العمق القديم للمقارنة فقط.",
        "",
        "| الحالة | العدد | معرّفات الأشخاص |",
        "|---|---|---|",
    ])
    for label, identifiers in findings:
        lines.append(f"| {label} | {len(identifiers)} | {_ids(identifiers)} |")

    deltas = Counter(generations[k] - depths[k] for k in connected if depths[k] is not None)
    lines.extend(["", "### تفسير فروق الأجيال", "",
                  "يقارن الفحص الأول الابن بأبيه في عمود العمق القديم. ويحسب الفحص الثاني "
                  "كل السلسلة من حسن بك. يمكن أن يمتد فرق واحد إلى أجيال من الذرية.", ""])
    for delta, count in sorted(deltas.items()):
        lines.append(f"- الجيل المحسوب ناقص العمق القديم يساوي `{delta:+d}` لدى {count} شخصًا.")
    if depth_gaps:
        lines.extend(["", "| الابن | الأب | عمق الابن القديم | عمق الأب القديم | جيل الابن المحسوب |",
                      "|---|---|---|---|---|"])
        for child in depth_gaps:
            father = fathers[child]
            lines.append(f"| {child} | {father} | {depths[child]} | {depths[father]} | "
                         f"{_cell(generations[child])} |")

    duplicates = [(key, ids) for key, ids in sorted(orders.items()) if len(ids) > 1]
    lines.extend(["", f"مجموعات الترتيب المكرّر لدى الأب نفسه ({len(duplicates)})", ""])
    for (father, order), ids in duplicates:
        lines.append(f"- الأب {father}، الترتيب {order}، الأبناء {_ids(ids)}.")
    lines.extend(["", *_year_review(rows, people), ""])
    return lines
