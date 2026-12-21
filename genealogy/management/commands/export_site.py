"""Export the public family tree to the local website checkout."""
import json
import os
import re
import shutil
import stat
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import URLValidator
from django.db import DatabaseError, connection
from django.db.models import F

from genealogy.kinship import ROOT_ID
from genealogy.models import Person


UI = ("index.html", "assets/tree.css", "assets/app.js", "assets/family.js")
SHARED = ["cabinet.css", "craft.js", "fonts/amiri-LICENSE.txt", "fonts/plex-LICENSE.txt"] + [
    f"fonts/{face}-{script}-{weight}.woff2"
    for face, weights in (("amiri", (400, 700)), ("plex", (400, 600)))
    for script in ("arabic", "latin") for weight in weights
]


validate_http_url = URLValidator(schemes=["http", "https"])
# Parse the authority before looking at the query. An @ in ?ref=user@example.org
# must never make a malformed hostname look like a username.
_SOCIAL_AUTHORITY = re.compile(
    r"(?:[^:@/?#]+(?::[^:@/?#]*)?@)?"
    r"(?P<host>\[[a-f0-9:.]+\]|[a-z0-9\u00a1-\uffff.-]+)(?::[0-9]{1,5})?",
    re.ASCII | re.IGNORECASE,
)
_SOCIAL_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]")


def public_link(value, field, row_id):
    """Mirror socialHref in app.js. Both use checks/social_urls.json for regression tests."""
    if value is None or value == "":
        return None
    try:
        if not isinstance(value, str) or re.search(r"[\s\\]|%(?![0-9a-fA-F]{2})", value):
            raise ValueError
        # Decode once for inspection only. Keep escaped separators and query data intact.
        if _SOCIAL_CONTROL.search(unquote(value, errors="strict")):
            raise ValueError
        parts = urlsplit(value)
        authority = _SOCIAL_AUTHORITY.fullmatch(parts.netloc)
        if not authority or re.search(r"[\u3002\uff0e\uff61]", authority["host"]):
            raise ValueError
        validate_http_url(f"{parts.scheme}://{parts.netloc}")
        _ = parts.port  # urllib rejects values outside 0..65535
    except (ValidationError, ValueError):
        raise CommandError(f"رابط تواصل غير صالح في الحقل {field} للشخص row_id={row_id}.") from None
    return value


def tree_json():
    # Opening a missing SQLite database would create it.
    if not connection.is_in_memory_db() and not Path(connection.settings_dict["NAME"]).is_file():
        raise CommandError("قاعدة SQLite غير موجودة.")
    # A single joined SELECT gives one SQLite snapshot, including family visibility.
    people = list(
        Person.objects.filter(family__hidden_flg=False)
        .annotate(family_name=F("family__family_name"))
        .values("row_id", "name", "family_name", "father_id", "birth_year", "death_year",
                "facebook_url", "linkedin_url", "sibling_order")
    )
    orders = {p["row_id"]: p.pop("sibling_order") for p in people}
    for person in people:
        if "private_note" in person or "note" in person:
            raise CommandError("لا يسمح بتصدير الملاحظات ضمن بيانات الشجرة.")
        if person["father_id"] not in orders:
            person["father_id"] = None
        for key in ("facebook_url", "linkedin_url"):
            person[key] = public_link(person[key], key, person["row_id"])

    def sort_key(person):
        pk, father = person["row_id"], person["father_id"]
        if father is None:
            return (0, pk)
        order = orders[pk]
        return (1, father, order is None, order, pk)

    people.sort(key=sort_key)
    # In v1, root_id anchors generation 1. Visible roots have father_id=None.
    anchor = ROOT_ID if ROOT_ID in orders else None
    data = {"schema_version": 1, "root_id": anchor, "people": people}
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def check_path(path, *, directory=False):
    """Allow missing outputs, but never follow links, including Windows junctions."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0):
        raise CommandError(f"مسار النشر رابط أو مفصل مجلدات غير مسموح به: {path}")
    if not (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode):
        raise CommandError(f"نوع الملف أو المجلد غير صحيح: {path}")
    return True


def site_root(override):
    if override is None:
        config = settings.PRIVATE_DIR / "publish.json"
        try:
            override = json.loads(config.read_text(encoding="utf-8-sig"))["site_root"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CommandError(f"تعذّرت قراءة site_root من {config}. يمكن تحديد --site-root.") from exc
    if not isinstance(override, (str, Path)) or not str(override).strip():
        raise CommandError("يجب أن يحدّد site_root مسار جذر الموقع.")
    root = Path(override).absolute()
    for parent in reversed(root.parents):
        check_path(parent, directory=True)
    if not check_path(root, directory=True):
        raise CommandError(f"جذر الموقع غير موجود: {root}")
    root = root.resolve(strict=True)
    if root.name.casefold() == "tree":
        raise CommandError("حدّد جذر الموقع في site_root، واستبعد مجلد tree من المسار.")
    return root


def _recovery_directory(tree):
    private = settings.PRIVATE_DIR
    for directory in (*reversed(private.parents), private):
        check_path(directory, directory=True)
    if private.resolve(strict=True).is_relative_to(tree.parent):
        raise CommandError("يجب أن يكون مجلد الاستعادة الخاص خارج جذر الموقع.")
    return Path(mkdtemp(dir=private, prefix="publish-recovery-"))


def _copy_checked(source, destination):
    shutil.copy2(source, destination)
    if destination.read_bytes() != source.read_bytes():
        raise OSError(f"فشل التحقق من النسخة الاحتياطية للملف {source}")


def _rollback(replaced):
    errors = []
    for target, pending, backup in reversed(replaced):
        try:
            if backup is None:
                target.unlink()
            else:
                # The private directory can be on another drive. Replace only from staging.
                _copy_checked(backup, pending)
                os.replace(pending, target)
        except OSError as exc:
            errors.append(f"{target} ({exc})")
    return errors


def _remove_if_empty(directory):
    # A locked new file may remain. Do not mask the rollback error with a failed rmdir.
    if not any(directory.iterdir()):
        directory.rmdir()


def _register_cleanup(stack, action, *args):
    # Each ExitStack handler sees the error left by the previous handler.
    def on_exit(_type, error, _traceback):
        try:
            action(*args)
        except OSError as exc:
            if error is None:
                raise
            raise CommandError(f"{error}\nتعذّر التنظيف. {exc}") from error

    stack.push(on_exit)


def publish(tree, files):
    targets = {tree / name: content for name, content in files.items()}
    directories = dict.fromkeys([tree, *(p.parent for p in targets)])
    missing = [d for d in directories if not check_path(d, directory=True)]
    existing = {p for p in targets if check_path(p)}
    with ExitStack() as created, ExitStack() as staging:
        for directory in missing:
            directory.mkdir()
            _register_cleanup(created, _remove_if_empty, directory)
        temp = TemporaryDirectory(dir=tree, prefix=".publish-")
        _register_cleanup(staging, temp.cleanup)
        with ExitStack() as backups:
            recovery = _recovery_directory(tree) if existing else None
            if recovery:
                _register_cleanup(backups, shutil.rmtree, recovery)
            staged = []
            for target, content in targets.items():
                pending = Path(temp.name) / target.name
                pending.write_bytes(content)
                if pending.read_bytes() != content:
                    raise CommandError(f"فشل التحقق من الملف المؤقت: {target}")
                backup = None
                if target in existing:
                    backup = recovery / target.relative_to(tree)
                    backup.parent.mkdir(exist_ok=True)
                    _copy_checked(target, backup)
                staged.append((target, pending, backup))

            replaced = []
            try:
                for target, pending, backup in staged:
                    os.replace(pending, target)
                    replaced.append((target, pending, backup))
            except BaseException as exc:
                # Keep the originals even if the rollback itself is interrupted.
                discard_backups = backups.pop_all()
                errors = _rollback(replaced)
                if errors:
                    message = f"تعذّر تصدير الشجرة. {target} ({exc})\nفشلت الاستعادة. " + "\n".join(errors)
                    if recovery:
                        message += f"\nحُفظت النسخ السابقة في {recovery}"
                    raise CommandError(message) from exc
                backups.push(discard_backups)
                raise
            created.pop_all()


class Command(BaseCommand):
    help = "تصدير شجرة العائلة إلى مجلد tree داخل جذر الموقع المحلي."

    def add_arguments(self, parser):
        parser.add_argument("--site-root", help="جذر الموقع لهذه المرة فقط.")
        parser.add_argument("--data-only", action="store_true", help="تحديث ملف البيانات وحده.")

    def handle(self, *args, **options):
        try:
            root = site_root(options["site_root"])
            files = {}
            if not options["data_only"]:
                for name in SHARED:
                    shared = root / "assets" / name
                    try:
                        shared.read_bytes()
                    except OSError as exc:
                        raise CommandError(f"ملف الهوية المشتركة مفقود أو غير مقروء: {shared}") from exc
                source = settings.BASE_DIR / "public_site" / "tree"
                files = {name: (source / name).read_bytes() for name in UI}
            files["data/tree.v1.json"] = tree_json()
            tree = root / "tree"
            publish(tree, files)
        except (OSError, ValueError, DatabaseError) as exc:
            raise CommandError(f"تعذّر تصدير الشجرة. {exc}") from exc
        self.stdout.write(f"تم تصدير {len(files)} من الملفات إلى {tree}")
