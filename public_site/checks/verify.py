"""Real-data checks run on an isolated Windows project replica. Never publish to the owner's site."""
from contextlib import closing, contextmanager
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from serve import preview

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
SOURCE = PROJECT / "public_site"
DB = PROJECT / "private/family.sqlite3"
JSON_FILE = "tree/data/tree.v1.json"
STATIC = ("tree/index.html", "tree/assets/app.js", "tree/assets/family.js", "tree/assets/tree.css")
MARK = "private-fixture-71Dec"
CMD = "publish_tree.cmd"


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def inventory(folder):
    return {p.relative_to(folder).as_posix(): (digest(p), p.stat().st_mtime_ns)
            for p in folder.rglob("*") if p.is_file()}


def check_delta(before, after, permitted):
    changed = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
    assert changed <= set(permitted), f"Unexpected write: {changed - set(permitted)}"


def readonly(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def verify_public(root, db=DB):
    """Cross-check against a separate SQL projection, including order, values and references."""
    raw = (root / JSON_FILE).read_bytes()
    data = json.loads(raw.decode("utf-8"))
    assert raw == (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()
    with closing(readonly(db)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        total = conn.execute("SELECT COUNT(*) FROM genealogy_person").fetchone()[0]
        expected = [dict(r) for r in conn.execute("""
            WITH visible AS (
                SELECT p.*, f.family_name FROM genealogy_person p
                JOIN genealogy_family f ON f.row_id = p.family_id WHERE f.hidden_flg = 0
            )
            SELECT c.row_id, c.name, c.family_name, dad.row_id AS father_id,
                   c.birth_year, c.death_year, NULLIF(c.facebook_url, '') AS facebook_url,
                   NULLIF(c.linkedin_url, '') AS linkedin_url, NULLIF(c.note, '') AS note,
                   NULLIF(c.wikipedia_url, '') AS wikipedia_url, NULLIF(c.bio_url, '') AS bio_url
            FROM visible c LEFT JOIN visible dad ON dad.row_id = c.father_id
            ORDER BY dad.row_id,
                     CASE WHEN dad.row_id IS NULL THEN c.row_id END,
                     c.sibling_order IS NULL, c.sibling_order, c.row_id
        """)]
    ids = {r["row_id"] for r in expected}
    reference = {"schema_version": 1, "root_id": 1 if 1 in ids else None, "people": expected}
    assert len(ids) == len(expected)
    assert json.dumps(data, sort_keys=True) == json.dumps(reference, sort_keys=True), "Public contract mismatch"
    assert all(p["father_id"] is None or p["father_id"] in ids for p in data["people"])
    for rel in STATIC:
        assert (root / rel).read_bytes() == (SOURCE / rel).read_bytes(), rel
    for rel in inventory(SOURCE / "assets"):
        assert digest(root / "assets" / rel) == digest(SOURCE / "assets" / rel), rel
    for folder in ("tree", "assets"):
        for path in (root / folder).rglob("*"):
            if path.is_file():
                raw_file = path.read_bytes()
                assert MARK.encode() not in raw_file, "Unexpected private marker"
                if path != root / JSON_FILE:
                    assert b'window.records' not in raw_file and b'"people":' not in raw_file, "Duplicate data"
    print(f"Public projection matched: visible={len(ids)}, excluded={total-len(ids)}, "
          f"extra fields/hidden rows/hidden links=0, sha256={digest(root / JSON_FILE)}", flush=True)
    return len(ids)


@contextmanager
def local_site(root, log):
    with preview(root, probes=log) as server:
        server.routes["/a/b/"] = ("a/b/index.html", "text/html; charset=utf-8")
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/tree/"
        finally:
            server.shutdown()
            worker.join()


def fixture(root):
    (root / "a/b").mkdir(parents=True)
    (root / "index.html").write_text("<title>Owner</title>", encoding="utf8")
    (root / "robots.txt").write_text("User-agent: *", encoding="utf8")
    (root / "a/b/index.html").write_text(
        '<!doctype html><html lang="ar" dir="rtl"><meta charset=utf-8>'
        '<link rel="stylesheet" href="../../assets/cabinet.css">'
        '<script defer src="../../assets/craft.js"></script>'
        '<div id="inlay"></div><div id="case"><div id="rim"></div><div id="inside">'
        '<div id="ornaments"></div><main>الموسوعة</main></div></div></html>', encoding="utf8")
    shutil.copytree(SOURCE / "assets", root / "assets")
    (root / "assets/owner.txt").write_text("owner", encoding="ascii")


def replica(work, target):
    """Copy only the app and its launcher. No owner settings, secrets or working database."""
    work.mkdir()
    for folder in ("config", "genealogy", "public_site/tree", "public_site/assets"):
        shutil.copytree(PROJECT / folder, work / folder, ignore=shutil.ignore_patterns("__pycache__"))
    for file in (CMD, "manage.py"):
        shutil.copy2(PROJECT / file, work / file)
    # A local venv launcher with access to the project's already installed packages.
    venv = work / ".venv"
    (venv / "Scripts").mkdir(parents=True)
    shutil.copy2(PROJECT / ".venv/Scripts/python.exe", venv / "Scripts/python.exe")
    shutil.copy2(PROJECT / ".venv/pyvenv.cfg", venv)
    packages = venv / "Lib/site-packages"
    packages.mkdir(parents=True)
    (packages / "project.pth").write_text(str(PROJECT / ".venv/Lib/site-packages") + "\n", encoding="utf8")
    private = work / "private"
    private.mkdir()
    (private / "publish.json").write_text(json.dumps({"site_root": str(target)}), encoding="utf8")
    db = private / "family.sqlite3"
    with closing(readonly(DB)) as source, closing(sqlite3.connect(db)) as dest:
        source.backup(dest)
    (work / "git.cmd").write_text("@echo forbidden>git-called.txt\n@exit /b 1\n", encoding="ascii")
    return db


def check_publish_matrix(publish, configured, override, private):
    """Use the already verified full export as the reference for all eight runs."""
    outputs = (*STATIC, JSON_FILE)
    expected = {rel: digest(configured / rel) for rel in outputs}
    private_files = inventory(private)
    for root in (configured, override):
        (root / "tree/keep.txt").write_bytes(b"unrelated tree file")
    for direct, use_override, data_only in product((False, True), (False, True), (True, False)):
        target, other = (override, configured) if use_override else (configured, override)
        args = ["--site-root", target] if use_override else []
        if data_only:
            args.append("--data-only")
        label = " / ".join(("manage.py" if direct else CMD, "override" if use_override else "config",
                            "data-only" if data_only else "full"))
        # Make a no-op fail, and make an unintended UI refresh in data-only mode observable.
        for rel in outputs:
            (target / rel).write_bytes(f"stale {label} {rel}".encode())
        before, untouched = inventory(target), inventory(other)
        publish(*args, direct=direct)
        after = inventory(target)
        required = (JSON_FILE,) if data_only else outputs
        check_delta(before, after, required)
        for rel in required:
            assert before[rel][0] != after[rel][0] == expected[rel], (label, rel)
        assert inventory(other) == untouched, label
        assert inventory(private) == private_files, label
        print(f"Verified {label}: files replaced={len(required)}, other files untouched", flush=True)


def cache_families(database):
    """Keep the real visible families. Fill gaps only in the temporary copy, never unhide private rows."""
    with closing(sqlite3.connect(database)) as conn:
        families = [row[0] for row in conn.execute("""
            SELECT p.family_id FROM genealogy_person p JOIN genealogy_family f ON f.row_id=p.family_id
            WHERE f.hidden_flg=0 GROUP BY p.family_id ORDER BY COUNT(*) DESC, p.family_id
        """)]
        while len(families) < 2:
            family = conn.execute("""
                INSERT INTO genealogy_family(created_at, updated_at, family_name, hidden_flg)
                VALUES (CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, ?, 0)
            """, (f"أسرة تجريبية {len(families) + 1}",)).lastrowid
            conn.execute("""
                INSERT INTO genealogy_person(created_at, updated_at, family_id, name, female_flg,
                    country, city, note, private_note, email_address, home_phone, mobile_phone, photo,
                    facebook_url, linkedin_url, wikipedia_url, bio_url)
                VALUES (CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, ?, 'اسم تجريبي', 0, '', '', '', '', '', '', '', '', '', '', '', '')
            """, (family,))
            families.append(family)
        conn.commit()
    return families


def check_cache(root, database, publish):
    families = cache_families(database)

    def show(visible):
        with closing(sqlite3.connect(database)) as conn:
            conn.execute("UPDATE genealogy_family SET hidden_flg=1")
            conn.executemany("UPDATE genealogy_family SET hidden_flg=0 WHERE row_id=?", [(i,) for i in visible])
            conn.commit()
        before = inventory(root)
        publish("--data-only")
        check_delta(before, inventory(root), (JSON_FILE,))
        count = verify_public(root, database)
        assert count >= len(visible) if visible else count == 0
        return count

    for label, initial, following in (("multiple", families, families[:-1]),
                                      ("one", families[:1], []), ("none", [], families[:1])):
        count = show(initial)
        old = f'"{digest(root / JSON_FILE)}"'
        probes = []
        with local_site(root, probes) as url:
            with subprocess.Popen(["node", HERE / "cache.cjs", url, str(count)], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True, encoding="utf8") as proc:
                try:
                    assert proc.stdout.readline().strip() == "update"
                    updated = show(following)
                    assert updated != count, label
                    new = f'"{digest(root / JSON_FILE)}"'
                    out, _ = proc.communicate(f"{updated}\n", timeout=60)
                    assert proc.returncode == 0, out
                finally:
                    if proc.poll() is None:
                        proc.kill()
        assert probes == [(None, 200, old), (old, 304, old), (old, 200, new), (new, 304, new)], (label, probes)
        print(f"Cache ({label}): 200 -> conditional 304 -> changed 200 -> reload 304, "
              f"visible {count} -> {updated}", flush=True)


def run_gate(temp):
    first, second = temp / "الموقع الأول", temp / "موقع ثانٍ"
    work = temp / "project"
    fixture(first)
    fixture(second)
    database = replica(work, first)
    config = work / "private/publish.json"
    original_cfg = config.read_bytes()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    env.pop("DJANGO_SETTINGS_MODULE", None)
    env.pop("PYTHONPATH", None)

    def publish(*args, direct=False, fails=False):
        executable = [work / ".venv/Scripts/python.exe", work / "manage.py", "export_site"] if direct else [work / CMD]
        result = subprocess.run([*executable, *args], cwd=work, env=env, capture_output=True, timeout=60)
        assert bool(result.returncode) == fails, (args, result.returncode, result.stderr.decode("utf8", "replace")[-800:])
        assert not (work / "git-called.txt").exists()

    before1, before2 = inventory(first), inventory(second)
    config.rename(config.with_suffix(".bak"))
    publish(fails=True)
    assert inventory(first) == before1 and inventory(second) == before2
    config.with_suffix(".bak").rename(config)
    publish()
    check_delta(before1, inventory(first), (*STATIC, JSON_FILE))
    assert inventory(second) == before2
    assert set(inventory(first / "tree")) == {p.removeprefix("tree/") for p in (*STATIC, JSON_FILE)}
    n = verify_public(first, database)
    original = inventory(first)
    publish("--site-root", second, direct=True)
    assert inventory(first) == original
    check_delta(before2, inventory(second), (*STATIC, JSON_FILE))
    assert digest(first / JSON_FILE) == digest(second / JSON_FILE)
    before2 = inventory(second)
    publish("--site-root", second / "tree", fails=True)
    assert not (second / "tree/tree").exists()
    assert inventory(first) == original and inventory(second) == before2
    check_publish_matrix(publish, first, second, config.parent)
    original = inventory(first)
    # A junction pointing back to the chosen root must never turn / into /tree/.
    bad = temp / "junction"
    fixture(bad)
    snapshot = inventory(bad)
    import _winapi

    link = bad / "tree"
    _winapi.CreateJunction(str(bad), str(link))
    assert link.is_junction() and link.resolve() == bad.resolve()
    try:
        publish("--site-root", bad, fails=True)
        publish("--site-root", bad, "--data-only", fails=True)
    finally:
        link.rmdir()  # Remove only the verified fixture junction, never its target.
    assert inventory(bad) == snapshot
    print("Isolated launcher + two destinations + root junction (both modes) passed", flush=True)
    subprocess.run([sys.executable, HERE / "parity.py", first], check=True, timeout=300)
    with local_site(first, None) as url:
        subprocess.run(["node", HERE / "interaction.cjs", url, "--isolated"], check=True, timeout=240)
    # Deliberate markers are introduced only into the temporary database copy.
    with closing(sqlite3.connect(database)) as conn:
        conn.execute("""UPDATE genealogy_person SET private_note=?1, email_address=?1, mobile_phone=?1,
                        photo=?1, home_phone=?1, city=?1, country=?1""", (MARK,))
        conn.execute("UPDATE genealogy_marriage SET notes=?", (MARK,))
        conn.execute("""UPDATE genealogy_person SET name=? WHERE family_id IN
                     (SELECT row_id FROM genealogy_family WHERE hidden_flg=1)""", (MARK,))
        conn.commit()
    publish("--site-root", second)
    assert inventory(first) == original
    assert verify_public(second, database) == n and digest(first / JSON_FILE) == digest(second / JSON_FILE)
    before2 = inventory(second)
    publish("--site-root", second, "--data-only", direct=True)
    check_delta(before2, inventory(second), (JSON_FILE,))
    assert inventory(first) == original
    before2 = inventory(second)
    check_cache(first, database, publish)
    assert inventory(second) == before2
    assert config.read_bytes() == original_cfg
    print("ISOLATED GATE PASSED")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to enable assertions.")
    if len(sys.argv) == 2:
        verify_public(Path(sys.argv[1]).resolve(strict=True))
    elif len(sys.argv) == 1:
        with TemporaryDirectory(prefix="FamilyTreeQA-") as directory:
            run_gate(Path(directory))
    else:
        raise SystemExit("verify.py [site-root for read-only verification]")
