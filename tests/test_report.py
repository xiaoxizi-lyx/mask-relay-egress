import csv
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import report

DAY = date(2026, 1, 1)
OLD = b"192.0.2.0/28,US,US-CA,Glendale,\n2001:db8::/48,GB,GB-SC,Glasgow,"
NEW = b'192.0.2.16/28,US,US-MA,"Boston, MA",\n2001:db8::/48,GB,GB-SC,Aberdeen,'


class ReportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.changes = self.folder / report.DIFF_NAME

    def render(self, current=NEW, previous=OLD, gap=1):
        return report.render(
            DAY, "example/repo", report.parse(current), "abc", self.folder,
            DAY - timedelta(days=gap) if previous else None,
            report.parse(previous) if previous else None,
        )

    def test_first_day(self):
        title, notes = self.render(previous=None)
        self.assertIn("首期", title)
        self.assertIn("| 2026-01-01 | 1 | 1 | 2 |", notes)
        self.assertNotIn("新增", notes)
        self.assertFalse(self.changes.exists())

    def test_reordering_and_equivalent_ipv6(self):
        raw = b"\xef\xbb\xbf2001:0db8:0::/48,GB,GB-SC,Glasgow,\r\n192.0.2.0/28,US,US-CA,Glendale,\r\n"
        title, notes = self.render(current=raw)
        self.assertIn("无变化", title)
        self.assertIn("2025-12-31", notes)
        self.assertNotIn("没有归档", notes)
        self.assertFalse(self.changes.exists())

    def test_changes_in_markdown_and_csv(self):
        title, notes = self.render()
        self.assertIn("新增 1 · 移除 1 · 位置变化 1", title)
        for value in ("Glasgow", "Aberdeen", "Boston, MA", "192.0.2.0/28", "2001:db8::/48"):
            self.assertIn(value, notes)
        with self.changes.open(newline="", encoding="utf-8") as f:
            changes = {row["change"]: row for row in csv.DictReader(f)}
        self.assertEqual(changes["added"]["new_city"], "Boston, MA")
        self.assertEqual(changes["removed"]["old_city"], "Glendale")
        self.assertEqual(changes["changed"]["old_city"], "Glasgow")
        self.assertEqual(changes["changed"]["new_city"], "Aberdeen")

    def test_gap(self):
        _, notes = self.render(gap=2)
        self.assertIn("2025-12-30", notes)
        self.assertIn("前一天没有归档", notes)

    def test_all_location_fields_and_markdown(self):
        raw = b"192.0.2.0/28,CA,,City | West,\n2001:db8::/48,GB,GB-SC,Glasgow,G1"
        title, notes = self.render(current=raw)
        self.assertIn("位置变化 2", title)
        self.assertIn(r"City \| West", notes)
        self.assertIn("G1", notes)
        self.assertIn("新增国家和地区代码 CA", notes)
        self.assertIn("移除国家和地区代码 US", notes)

    def test_large_change_keeps_every_row_in_csv(self):
        many = b"".join(f"198.51.100.{i}/32,CA,,Montreal,\n".encode() for i in range(200))
        with patch.object(report, "NOTES_BUDGET", 3000):
            _, notes = self.render(current=many + NEW)
        self.assertLess(len(notes.encode()), 3000)
        self.assertIn("正文列出", notes)
        for kind in report.LABELS.values():
            self.assertIn(f"| {kind} | `", notes)
        with self.changes.open(newline="", encoding="utf-8") as f:
            self.assertEqual(len(list(csv.DictReader(f))), 203)

    def test_invalid_data(self):
        for raw in (b"", b"<html>error</html>", b"invalid/24,US,,,", OLD + b"\n" + OLD, OLD[:-1]):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                report.parse(raw)
