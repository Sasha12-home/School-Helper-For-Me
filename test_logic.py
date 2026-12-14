"""Тести логіки без Telegram: python -m unittest"""
import unittest
from datetime import date

from storage import Storage
from utils import compute_stats, format_task, parse_date, parse_time, parse_weekday

TODAY = date(2026, 11, 9)  # понеділок


class UtilsTests(unittest.TestCase):
    def test_parse_date_ok(self):
        self.assertEqual(parse_date("завтра", TODAY), date(2026, 11, 10))
        self.assertEqual(parse_date("Сьогодні", TODAY), TODAY)
        self.assertEqual(parse_date("25.11.2026", TODAY), date(2026, 11, 25))
        self.assertEqual(parse_date("25.11", TODAY), date(2026, 11, 25))

    def test_parse_date_without_year_goes_to_next_year(self):
        self.assertEqual(parse_date("01.02", TODAY), date(2027, 2, 1))

    def test_parse_date_errors(self):
        for bad in ["abc", "32.01.2026", "30.02.2027", "01.11.2026", "", "10-11-2026"]:
            with self.assertRaises(ValueError, msg=bad):
                parse_date(bad, TODAY)

    def test_parse_time(self):
        self.assertEqual(parse_time("7:05"), "07:05")
        for bad in ["24:00", "12:60", "abc", "1930"]:
            with self.assertRaises(ValueError, msg=bad):
                parse_time(bad)

    def test_parse_weekday(self):
        self.assertEqual(parse_weekday("Пн"), 0)
        self.assertEqual(parse_weekday("нд"), 6)
        self.assertIsNone(parse_weekday("xx"))


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.db = Storage(":memory:")
        self.db.add_user(1)

    def test_task_lifecycle(self):
        t = self.db.add_task(1, "Математика", "№5", date(2026, 11, 12))
        self.assertEqual([x.id for x in self.db.open_tasks(1)], [t.id])
        self.assertTrue(self.db.mark_done(t.id, 1, TODAY))
        self.assertFalse(self.db.mark_done(t.id, 1, TODAY))  # вдруге не можна
        self.assertEqual(self.db.open_tasks(1), [])
        self.assertTrue(self.db.delete_task(t.id, 1))
        self.assertFalse(self.db.delete_task(t.id, 1))

    def test_tasks_are_private(self):
        self.db.add_user(2)
        t = self.db.add_task(1, "Фізика", "§3", date(2026, 11, 12))
        self.assertFalse(self.db.delete_task(t.id, 2))
        self.assertFalse(self.db.mark_done(t.id, 2, TODAY))
        self.assertEqual(self.db.open_tasks(2), [])

    def test_sorted_by_deadline(self):
        self.db.add_task(1, "А", "x", date(2026, 11, 20))
        self.db.add_task(1, "Б", "x", date(2026, 11, 10))
        self.assertEqual([t.subject for t in self.db.open_tasks(1)], ["Б", "А"])

    def test_postpone(self):
        t = self.db.add_task(1, "Хімія", "x", date(2026, 11, 12))
        self.assertEqual(self.db.postpone(t.id, 1), date(2026, 11, 13))
        self.assertIsNone(self.db.postpone(999, 1))

    def test_schedule(self):
        self.db.set_day_schedule(1, 0, ["Математика", "Фізика"])
        self.assertEqual(self.db.get_schedule(1), {0: ["Математика", "Фізика"]})
        self.db.set_day_schedule(1, 0, ["Історія"])
        self.assertEqual(self.db.get_schedule(1), {0: ["Історія"]})
        self.db.set_day_schedule(1, 0, [])
        self.assertEqual(self.db.get_schedule(1), {})

    def test_remind_time(self):
        self.assertEqual(self.db.get_user(1).remind_time, "19:00")
        self.db.set_remind_time(1, "20:30")
        self.assertEqual(self.db.get_user(1).remind_time, "20:30")

    def test_class(self):
        self.db.add_user(2)
        cls = self.db.create_class(1, "11-А")
        self.assertEqual(self.db.get_user(1).class_id, cls.id)
        self.assertEqual(self.db.find_class(cls.code).id, cls.id)
        self.assertIsNone(self.db.find_class("NOPE"))
        self.db.set_user_class(2, cls.id)
        self.assertEqual(sorted(self.db.class_members(cls.id)), [1, 2])


class StatsTests(unittest.TestCase):
    def test_stats(self):
        db = Storage(":memory:")
        db.add_user(1)
        a = db.add_task(1, "Математика", "x", date(2026, 11, 10))
        b = db.add_task(1, "Математика", "x", date(2026, 11, 5))   # прострочене
        db.add_task(1, "Математика", "y", date(2026, 11, 6))       # ще одне прострочене
        c = db.add_task(1, "Фізика", "x", date(2026, 11, 9))
        db.mark_done(a.id, 1, date(2026, 11, 9))                    # вчасно
        db.mark_done(c.id, 1, date(2026, 11, 12))                   # із запізненням
        s = compute_stats(db.all_tasks(1), TODAY)
        self.assertEqual((s["total"], s["done"], s["on_time"], s["late"], s["overdue"]), (4, 2, 1, 1, 2))
        self.assertEqual(s["problem_subject"], "Математика")

    def test_empty(self):
        s = compute_stats([], TODAY)
        self.assertEqual(s["total"], 0)
        self.assertIsNone(s["problem_subject"])

    def test_format_overdue(self):
        db = Storage(":memory:")
        db.add_user(1)
        t = db.add_task(1, "Хімія", "§1", date(2026, 11, 1))
        self.assertIn("ПРОСТРОЧЕНО", format_task(t, TODAY))


if __name__ == "__main__":
    unittest.main()
