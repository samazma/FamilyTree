from unittest import TestCase

from genealogy.years import hijri_to_gregorian, hijri_year_span, migration_year


class YearTests(TestCase):
    def test_first_of_rajab_in_civil_calendar(self):
        # 1 Rajab 1446 is January 1, 2025. A one-day shift changes the answer.
        for hijri, gregorian in ((1297, 1880), (1445, 2024), (1446, 2025), (1447, 2025)):
            with self.subTest(hijri=hijri):
                self.assertEqual(hijri_to_gregorian(hijri), gregorian)

    def test_only_four_digit_gregorian_results(self):
        self.assertEqual(hijri_to_gregorian(390), 1000)
        self.assertEqual(hijri_to_gregorian(9665), 9999)
        for value in (0, -1, 389, 9666, 10**20, 1445.5, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                hijri_to_gregorian(value)

    def test_gregorian_has_priority(self):
        self.assertEqual(migration_year(" ١٨٧٩ ", "1297"), 1879)
        self.assertEqual(migration_year(1980, "11؟؟"), 1980)

    def test_either_year_in_the_civil_span_is_valid(self):
        span = hijri_year_span(1445)
        self.assertEqual(span, (2023, 2024))
        self.assertEqual(hijri_year_span(1429), (2008, 2008))
        self.assertNotIn(2022, span)
        self.assertNotIn(2025, span)
        self.assertEqual(migration_year(2025, 1445), 2025)

    def test_missing_year_and_hijri_fallback(self):
        self.assertIsNone(migration_year(None, "  "))
        self.assertEqual(migration_year("", "١٤٤٥"), 2024)
        self.assertEqual(migration_year(None, 1297), 1880)

    def test_synthetic_uncertain_hijri_year_needs_review(self):
        with self.assertRaises(ValueError):
            migration_year(None, "11؟؟")

    def test_invalid_years_are_not_guessed(self):
        for value in ("0200", "999", "10000", "1_980", "+1980", "1980.0", "٢٠٠؟"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                migration_year(value, "1445")
