"""Compare the exported JavaScript and Python on the same public father map."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from genealogy.kinship import ROOT_ID, depths, generation, kinship, lineage


def relation(first, second, fathers):
    match = kinship(first, second, fathers)
    if match is None:
        return None
    return [match.ancestor_id, match.first_path, match.second_path]


def compare(actual, expected, context):
    if actual != expected:
        raise ValueError(f"{context}: expected {expected}, got {actual}")


def check(family_js, raw, label):
    data = json.loads(raw)
    fathers = {p["row_id"]: p["father_id"] for p in data["people"]}
    count = len(fathers)
    compare(count, len(data["people"]), "unique IDs")
    compare(data["root_id"], ROOT_ID if ROOT_ID in fathers else None, "generation anchor ID")
    if any(parent is not None and parent not in fathers for parent in fathers.values()):
        raise ValueError("Father outside public data")

    levels = depths(fathers)
    defined = sorted(set(levels.values()) - {None})
    checked = 0
    command = ["node", HERE / "parity.cjs", family_js.resolve()]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            proc.stdin.write(raw)
            proc.stdin.close()
            compare(json.loads(proc.stdout.readline()), defined, "generation index")
            for first, line in zip(fathers, proc.stdout, strict=True):
                person, level, path, pairs = json.loads(line)
                compare(person, first, "row ID")
                compare(level, levels[first], f"generation {first}")
                compare(level, generation(first, fathers), f"individual generation {first}")
                compare(path, lineage(first, fathers), f"lineage {first}")
                for second, (other, result) in zip(fathers, pairs, strict=True):
                    compare(other, second, "column ID")
                    compare(result, relation(first, second, fathers), f"pair {first},{second}")
                    checked += 1
            if proc.wait():
                raise ValueError(f"Node exited with code {proc.returncode}")
        finally:
            if proc.poll() is None:
                proc.kill()

    compare(checked, count * count, "ordered pair count")
    print(f"{label}: people={count} generations_checked={count} lineages={count} "
          f"ordered_pairs={checked} mismatches=0")


def reference_cases(family_js):
    # Reference, father, grandfather, paternal sibling, cousins and a detached branch.
    fathers = {1: 2, 2: 3, 3: None, 4: 2, 5: 4, 6: 1, 8: None, 9: 8, 10: 8}
    compare(depths(fathers), {1: 1, 2: 0, 3: -1, 4: 1, 5: 2, 6: 2,
                              8: None, 9: None, 10: None}, "reference generations")
    for (a, b), expected in {
        (1, 1): [1, [1], [1]],
        (2, 1): [2, [2], [1, 2]],
        (1, 4): [2, [1, 2], [4, 2]],
        (5, 6): [2, [5, 4, 2], [6, 1, 2]],
        (3, 1): [3, [3], [1, 2, 3]],
        (1, 9): None,
        (9, 10): [8, [9, 8], [10, 8]],
    }.items():
        compare(relation(a, b, fathers), expected, f"reference pair {a},{b}")

    # A later ID is the sole visible root. Compare family.js against explicit
    # expectations for every Hassan child and a descendant of Muhammad (2).
    qubadh = {20: None, 1: 20, **{pk: 1 for pk in range(2, 11)}, 11: 2}
    compare(depths(qubadh), {20: 0, 1: 1, **dict.fromkeys(range(2, 11), 2), 11: 3}, "generation zero")
    compare(lineage(11, qubadh), [11, 2, 1, 20], "visible root above anchor")
    for sibling in range(3, 11):
        compare(relation(sibling, 11, qubadh), [1, [sibling, 1], [11, 2, 1]], "Hassan as nearest ancestor")

    detached = {8: None, 9: 8, 10: 8}
    compare(depths(detached), dict.fromkeys(detached), "missing root")
    for label, parents in [
        ("reference", fathers), ("generation_zero", qubadh), ("missing_root", detached), ("empty", {}),
    ]:
        people = [{"row_id": child, "father_id": parent} for child, parent in parents.items()]
        data = {"schema_version": 1, "root_id": 1 if 1 in parents else None, "people": people}
        check(family_js, json.dumps(data).encode(), label)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site_root", type=Path)
    tree = parser.parse_args().site_root / "tree"
    family_js = tree / "assets" / "family.js"
    raw = (tree / "data" / "tree.v1.json").read_bytes()
    reference_cases(family_js)
    check(family_js, raw, "published")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"Parity failed: {error}")
