"""Import the local Access database once, reporting verification outside SQLite."""
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction
from django.utils import timezone

from genealogy.audit import audit_lines
from genealogy.importer import import_snapshot, prepare, require_empty


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest().upper()


def extract(source, output):
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = Path(__file__).resolve().parents[2] / "read_access.ps1"
    process = subprocess.run(
        [str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
         "-File", str(script), "-Source", str(source), "-Destination", str(output)],
        capture_output=True, timeout=120,
    )
    if process.returncode:
        raise ValidationError(process.stderr.decode(errors="replace").strip() or "تعذّرت قراءة DAO.")


def read_snapshot(source, lines):
    before = sha256(source)
    lines.append(f"- SHA-256 قبل القراءة `{before}`")
    backups = settings.PRIVATE_DIR / "backups"
    backups.mkdir(exist_ok=True)
    backup = backups / f"family-{before}.mdb"
    with TemporaryDirectory(dir=settings.PRIVATE_DIR, prefix="access-") as folder:
        temporary = Path(folder)
        if not backup.exists():
            copy = temporary / "original.mdb"
            shutil.copyfile(source, copy)
            if sha256(copy) != before:
                raise ValidationError("تعذّر توثيق نسخة المصدر قبل الترحيل.")
            copy.replace(backup)
        if sha256(backup) != before:
            raise ValidationError("بصمة النسخة الاحتياطية لا تطابق المصدر.")
        output = temporary / "tables.json"
        try:
            extract(source, output)
        finally:
            after = sha256(source)
            lines.append(f"- SHA-256 بعد القراءة `{after}`")
            if after != before:
                raise ValidationError("تغيّرت بصمة الملف أثناء القراءة. أُلغي النقل.")
        return json.loads(output.read_text(encoding="utf-8-sig"))


class Command(BaseCommand):
    help = "استيراد family.mdb للقراءة فقط إلى جداول الشجرة الفارغة."

    def handle(self, *args, **options):
        try:
            require_empty()
        except ValidationError as exc:
            raise CommandError(exc.messages[0]) from exc

        source = settings.BASE_DIR / "family.mdb"
        reports = settings.BASE_DIR / "Codex"
        reports.mkdir(exist_ok=True)
        report = reports / "MIGRATION_REPORT.md"
        pending = report.with_suffix(".tmp")
        timestamp = timezone.localtime().isoformat(timespec="seconds")
        lines = [
            "# تقرير ترحيل شجرة عائلة العظمة", "",
            f"- وقت التشغيل المحلي `{timestamp}`",
            "- المصدر `family.mdb` عبر PowerShell وDAO في وضع القراءة فقط.",
        ]
        try:
            raw = read_snapshot(source, lines)
            lines.extend([
                "- تطابقت البصمتان. حُذف ملف JSON المؤقت بعد تحميل البيانات.",
                f"- قرأ المستورد {len(raw['Last_Name'])} عائلة و{len(raw['Family'])} شخصًا "
                f"و{len(raw['Marriage'])} زواجًا من الجداول الأساسية.", "",
            ])
            warnings = []
            snapshot = prepare(raw, warnings)
            details = audit_lines(raw, snapshot.families, snapshot.people, snapshot.marriages)
            # Prepare the report before committing so a write failure rolls back the data.
            with transaction.atomic():
                results = import_snapshot(snapshot)
                rows = [
                    "## نتيجة المطابقة", "",
                    "| الجدول | المصدر | SQLite | أكبر معرّف وقيمة التسلسل |",
                    "|---|---:|---:|---:|",
                ]
                for model, expected, actual, highest in results:
                    rows.append(f"| {model} | {expected} | {actual} | {highest or '—'} |")
                rows.extend([
                    "",
                    "تطابقت معرّفات العائلات والأشخاص وكل القيم المنقولة بعد التحويل، "
                    "بما فيها أزواج المعرّفات وملاحظات الزواج. ولّدت SQLite معرّفات الزيجات.",
                    "",
                    "اجتازت البيانات التحقق من المراجع والجنس والدورات وعناوين البريد. "
                    "أُدرج الوالدان قبل الأبناء وضُبط الترقيم لكل جدول في معاملة واحدة.", "",
                ])
                if warnings:
                    rows.extend(["## قيم تحتاج مراجعة", "", *("- " + item for item in warnings), ""])
                pending.write_text("\n".join(lines + rows + details), encoding="utf-8")
        except (ValidationError, DatabaseError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
            reasons = exc.messages if isinstance(exc, ValidationError) else [str(exc)]
            failed = reports / "MIGRATION_FAILED.md"
            lines.extend(["", "## تعذّر الترحيل", "", *("- " + reason for reason in reasons), ""])
            failed.write_text("\n".join(lines), encoding="utf-8")
            raise CommandError(f"لم تُعتمد بيانات. راجع {failed}") from exc
        try:
            pending.replace(report)
        except OSError as exc:
            raise CommandError(
                f"اكتمل حفظ البيانات. التقرير محفوظ في {pending}، أغلق الملف الهدف وانقله إلى {report} دون إعادة الاستيراد."
            ) from exc
        self.stdout.write(self.style.SUCCESS(f"اكتمل الترحيل. {report}"))
