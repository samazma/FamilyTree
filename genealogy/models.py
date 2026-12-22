from collections import defaultdict

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models import F, Q

from .public_links import REFERENCE_FIELDS, validate_public_link


class TreeRecord(models.Model):
    row_id = models.AutoField("المعرّف", primary_key=True)
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)
    updated_at = models.DateTimeField("آخر تعديل", auto_now=True)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if kwargs.get("update_fields"):
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"updated_at"}
        # The local editor and programmatic edits must apply the same validation.
        with transaction.atomic():
            self.full_clean()
            return super().save(*args, **kwargs)


class Family(TreeRecord):
    family_name = models.CharField("اسم العائلة", max_length=150)
    hidden_flg = models.BooleanField("إخفاء العائلة", default=False)

    class Meta:
        verbose_name = "عائلة"
        verbose_name_plural = "العائلات"

    def __str__(self):
        return f"{self.family_name} ({self.pk})"


def descendant_ids(person_id):
    """Collect descendants through either parent in one database query."""
    if person_id is None:
        return set()
    children = defaultdict(list)
    for child, father, mother in Person.objects.values_list("pk", "father_id", "mother_id"):
        for parent in (father, mother):
            if parent is not None:
                children[parent].append(child)

    visited = {person_id}
    pending = [person_id]
    while pending:
        for child in children[pending.pop()]:
            if child not in visited:
                visited.add(child)
                pending.append(child)
    return visited - {person_id}


def role_errors(male_id, female_id, male_field, female_field):
    errors = {}
    if male_id is not None and Person.objects.filter(pk=male_id, female_flg=True).exists():
        errors[male_field] = "يجب اختيار شخص مسجّل بصفة ذكر."
    if female_id is not None and Person.objects.filter(pk=female_id, female_flg=False).exists():
        errors[female_field] = "يجب اختيار شخص مسجّل بصفة أنثى."
    return errors


class Person(TreeRecord):
    name = models.CharField("الاسم", max_length=150)
    family = models.ForeignKey(
        Family, verbose_name="العائلة", on_delete=models.PROTECT, related_name="people"
    )
    father = models.ForeignKey(
        "self", verbose_name="الأب", on_delete=models.PROTECT,
        null=True, blank=True, related_name="children_as_father",
    )
    mother = models.ForeignKey(
        "self", verbose_name="الأم", on_delete=models.PROTECT,
        null=True, blank=True, related_name="children_as_mother",
    )
    sibling_order = models.IntegerField("الترتيب بين الإخوة", null=True, blank=True)
    female_flg = models.BooleanField("أنثى", default=False)
    birth_year = models.IntegerField(
        "سنة الميلاد الميلادية", null=True, blank=True,
        validators=[MinValueValidator(1000), MaxValueValidator(9999)],
    )
    death_year = models.IntegerField(
        "سنة الوفاة الميلادية", null=True, blank=True,
        validators=[MinValueValidator(1000), MaxValueValidator(9999)],
    )
    country = models.CharField("البلد", max_length=100, blank=True)
    city = models.CharField("المدينة", max_length=100, blank=True)
    note = models.TextField(
        "ملاحظة عامة", blank=True,
        help_text="تظهر في بطاقة الشخص على الموقع العام إذا كانت عائلته ظاهرة.",
    )
    private_note = models.TextField(
        "ملاحظة خاصة", blank=True, default="",
        help_text="للمراجعة الداخلية وقوائم التدقيق. لا تُصدّر إلى الموقع.",
    )
    email_address = models.EmailField("البريد الإلكتروني", blank=True)
    home_phone = models.CharField("هاتف المنزل", max_length=50, blank=True)
    mobile_phone = models.CharField("الهاتف المحمول", max_length=50, blank=True)
    photo = models.CharField("مرجع الصورة", max_length=500, blank=True)
    facebook_url = models.URLField("رابط Facebook", max_length=500, blank=True)
    linkedin_url = models.URLField("رابط LinkedIn", max_length=500, blank=True)
    wikipedia_url = models.URLField("رابط ويكيبيديا", max_length=500, blank=True)
    bio_url = models.URLField("رابط السيرة أو المرجع", max_length=500, blank=True)

    class Meta:
        verbose_name = "شخص"
        verbose_name_plural = "الأشخاص"
        constraints = [
            models.CheckConstraint(
                condition=Q(father__isnull=True) | ~Q(father=F("row_id")),
                name="person_not_own_father",
            ),
            models.CheckConstraint(
                condition=Q(mother__isnull=True) | ~Q(mother=F("row_id")),
                name="person_not_own_mother",
            ),
            models.CheckConstraint(
                condition=Q(birth_year__isnull=True) | Q(birth_year__range=(1000, 9999)),
                name="person_birth_four_digits",
            ),
            models.CheckConstraint(
                condition=Q(death_year__isnull=True) | Q(death_year__range=(1000, 9999)),
                name="person_death_four_digits",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.pk})"

    def clean(self):
        super().clean()
        errors = role_errors(self.father_id, self.mother_id, "father", "mother")
        for field in REFERENCE_FIELDS:
            try:
                validate_public_link(getattr(self, field), field, self.pk)
            except ValidationError as exc:
                errors[field] = exc
        if self.pk is not None:
            if self.female_flg:
                if self.children_as_father.exists() or self.marriages_as_husband.exists():
                    errors["female_flg"] = "هذا الشخص مسجّل أبًا أو زوجًا في علاقة قائمة."
            elif self.children_as_mother.exists() or self.marriages_as_wife.exists():
                errors["female_flg"] = "هذا الشخص مسجّل أمًّا أو زوجةً في علاقة قائمة."

            descendants = descendant_ids(self.pk)
            for field, parent in (("father", self.father_id), ("mother", self.mother_id)):
                if parent == self.pk:
                    errors[field] = "لا يجوز اختيار الشخص نفسه ضمن والديه."
                elif parent in descendants:
                    errors[field] = "اختيار أحد أحفاد الشخص أو أبنائه ينشئ دورة في النسب."
        if errors:
            raise ValidationError(errors)


class Marriage(TreeRecord):
    husband = models.ForeignKey(
        Person, verbose_name="الزوج", on_delete=models.PROTECT,
        related_name="marriages_as_husband",
    )
    wife = models.ForeignKey(
        Person, verbose_name="الزوجة", on_delete=models.PROTECT,
        related_name="marriages_as_wife",
    )
    notes = models.TextField("ملاحظات", blank=True)

    class Meta:
        verbose_name = "زواج"
        verbose_name_plural = "الزيجات"
        constraints = [
            models.UniqueConstraint(
                fields=["husband", "wife"], name="unique_marriage_pair"
            ),
        ]

    def __str__(self):
        return f"زواج ({self.pk}) — الزوج {self.husband_id} والزوجة {self.wife_id}"

    def clean(self):
        super().clean()
        errors = role_errors(self.husband_id, self.wife_id, "husband", "wife")
        if errors:
            raise ValidationError(errors)
