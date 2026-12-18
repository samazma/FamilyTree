"""Paternal ancestry on the supplied set of people, keyed by row_id."""

from collections.abc import Container, Mapping
from dataclasses import dataclass


Fathers = Mapping[int, int | None]
ROOT_ID = 1


@dataclass
class Kinship:
    ancestor_id: int
    first_path: list[int]
    second_path: list[int]


def lineage(person_id: int, fathers: Fathers, *, stop_at: Container[int] = ()) -> list[int]:
    """Follow known fathers until the path ends or reaches an already processed ID."""
    path = []
    visited = set()
    current = person_id
    while current is not None and current in fathers and current not in stop_at:
        if current in visited:
            raise ValueError(f"دورة في سلسلة الأبوة عند الشخص {current}.")
        visited.add(current)
        path.append(current)
        current = fathers[current]
    return path


def depths(fathers: Fathers, root_id: int = ROOT_ID) -> dict[int, int | None]:
    """Assign the anchor 1 and its ancestors 0, -1, ...; resolve other paths once."""
    result = {person: 1 - distance for distance, person in enumerate(lineage(root_id, fathers))}
    for person in fathers:
        if person in result:
            continue
        for child in reversed(lineage(person, fathers, stop_at=result)):
            parent_depth = result.get(fathers[child])
            result[child] = None if parent_depth is None else parent_depth + 1
    return result


def generation(person_id: int, fathers: Fathers, root_id: int = ROOT_ID) -> int | None:
    """Offset from the anchor via the nearest shared ancestor, using only two paths."""
    relation = kinship(person_id, root_id, fathers)
    if relation is None:
        return None
    return 1 + len(relation.first_path) - len(relation.second_path)


def kinship(first_id: int, second_id: int, fathers: Fathers) -> Kinship | None:
    """Return both inclusive paths to the nearest common paternal ancestor."""
    first_path = lineage(first_id, fathers)
    second_path = lineage(second_id, fathers)
    first_positions = {ancestor: i for i, ancestor in enumerate(first_path)}
    for index, ancestor in enumerate(second_path):
        if ancestor in first_positions:
            return Kinship(
                ancestor_id=ancestor,
                first_path=first_path[: first_positions[ancestor] + 1],
                second_path=second_path[: index + 1],
            )
    return None
