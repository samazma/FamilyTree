from unittest import TestCase

from genealogy.kinship import Kinship, depths, generation, kinship, lineage


class KinshipTests(TestCase):
    fathers = {1: None, 2: 1, 3: 2, 4: 2, 5: 3, 6: 4, 7: None, 8: 7, 9: 7}

    def test_lineage_includes_person_and_root(self):
        self.assertEqual(lineage(5, self.fathers), [5, 3, 2, 1])
        self.assertEqual(generation(1, self.fathers), 1)
        self.assertEqual(generation(5, self.fathers), 4)
        self.assertEqual(generation(5, self.fathers, root_id=2), 3)

    def test_signed_depths_extend_above_hassan_and_to_other_branches(self):
        fathers = {8: 6, 7: 5, 6: 4, 5: 3, 4: 3, 3: None, 2: 4, 1: 4, 9: 1, 10: None}
        expected = {1: 1, 4: 0, 3: -1, 5: 0, 7: 1, 2: 1, 6: 1, 8: 2, 9: 2, 10: None}
        self.assertEqual(depths(fathers), expected)
        for person, number in expected.items():
            self.assertEqual(generation(person, fathers), number)
        self.assertEqual(kinship(7, 9, fathers), Kinship(3, [7, 5, 3], [9, 1, 4, 3]))
        self.assertEqual(depths({1: 2, 2: 3, 3: 4, 4: None})[4], -2)

    def test_nine_children_share_hassan_with_descendants_of_muhammad(self):
        # Qubadh (20) is the visible root. Hassan (1) is the generation anchor.
        children = range(2, 11)
        fathers = {20: None, 1: 20, **{pk: 1 for pk in children}, 11: 2, 12: 11}
        levels = depths(fathers)
        self.assertEqual((levels[20], levels[1]), (0, 1))
        self.assertEqual([levels[pk] for pk in children], [2] * 9)
        self.assertEqual(lineage(12, fathers), [12, 11, 2, 1, 20])
        for sibling in range(3, 11):
            self.assertEqual(kinship(sibling, 12, fathers), Kinship(1, [sibling, 1], [12, 11, 2, 1]))

    def test_missing_parent_breaks_connections_and_removing_anchor_disables_depths(self):
        self.assertEqual(depths({1: 8, 2: 8, 3: 2}), {1: 1, 2: None, 3: None})
        self.assertEqual(depths({2: 1, 3: 2}), {2: None, 3: None})
        self.assertEqual(depths({2: 1, 3: 2}, root_id=3), {2: 0, 3: 1})
        self.assertIsNone(generation(99, self.fathers))
        self.assertEqual(depths({}), {})

    def test_long_chain_is_iterative(self):
        fathers = {i: i + 1 for i in range(1, 2000)}
        fathers[2000] = None
        self.assertEqual(depths(fathers)[2000], -1998)
        self.assertEqual(depths(fathers, root_id=2000)[1], 2000)

    def test_nearest_common_ancestor_and_both_paths(self):
        self.assertEqual(kinship(5, 6, self.fathers), Kinship(2, [5, 3, 2], [6, 4, 2]))
        self.assertEqual(kinship(3, 4, self.fathers), Kinship(2, [3, 2], [4, 2]))
        self.assertEqual(kinship(2, 5, self.fathers), Kinship(2, [2], [5, 3, 2]))
        self.assertEqual(kinship(3, 3, self.fathers), Kinship(3, [3], [3]))

    def test_disconnected_branches_can_still_have_known_kinship(self):
        self.assertIsNone(generation(8, self.fathers))
        self.assertIsNone(kinship(5, 8, self.fathers))
        self.assertEqual(kinship(9, 8, self.fathers), Kinship(7, [9, 7], [8, 7]))

    def test_unavailable_parent_is_not_inferred_as_a_shared_ancestor(self):
        fathers = {2: 1, 3: 1, 4: 2}
        self.assertEqual(lineage(4, fathers), [4, 2])
        self.assertIsNone(generation(4, fathers))
        self.assertIsNone(kinship(2, 3, fathers))
        self.assertEqual(lineage(1, fathers), [])
        self.assertIsNone(kinship(1, 1, fathers))

    def test_cycles_are_rejected(self):
        for fathers in ({1: 1}, {1: 2, 2: 3, 3: 2}):
            with self.subTest(fathers=fathers), self.assertRaises(ValueError):
                lineage(1, fathers)
            with self.subTest(fathers=fathers), self.assertRaises(ValueError):
                depths(fathers)
            with self.subTest(fathers=fathers), self.assertRaises(ValueError):
                generation(1, fathers)
