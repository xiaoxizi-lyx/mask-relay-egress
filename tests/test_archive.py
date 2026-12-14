import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import archive

DAY = date(2026, 1, 2)
RAW = b"192.0.2.0/24,US,US-CA,Glendale,\r\n2001:db8::/48,GB,GB-SC,Glasgow,"


def asset(raw, name=archive.CSV_NAME):
    return {"name": name, "size": len(raw), "state": "uploaded", "url": "https://example.test/file",
            "digest": "sha256:" + archive.sha256(raw)}


def release(tag, draft=False, assets=None):
    return {"id": 1, "draft": draft, "prerelease": False, "tag_name": tag,
            "html_url": "https://example.test/", "assets": assets or []}


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_select_yesterday_and_resume_today(self):
        today = release("2026-01-02", draft=True)
        yesterday = release("2026-01-01")
        records = [release("2025-12-31"), today, release("other"), yesterday, release("2026-01-03")]
        with patch.object(archive, "api", return_value=records):
            self.assertEqual(archive.find_releases("example/repo", DAY), (today, yesterday))

    def test_existing_release_is_immutable(self):
        record = release(str(DAY))
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "example/repo", "GITHUB_STEP_SUMMARY": ""}), \
             patch.object(archive, "find_releases", return_value=(record, None)), \
             patch.object(archive, "publish") as publish, patch.object(archive, "update_index") as update:
            archive.main()
            publish.assert_not_called()
            update.assert_called_once_with("example/repo", record)

    def test_validate_snapshots_and_assets(self):
        with self.assertRaises(ValueError):
            archive.snapshot(RAW.splitlines()[0])
        with self.assertRaises(ValueError):
            archive.download(None)
        with patch.object(archive, "gh", return_value=RAW + b" "):
            with self.assertRaises(ValueError):
                archive.download(asset(RAW))

    def test_resume_draft_without_downloading_apple_again(self):
        draft = release(str(DAY), True, [asset(RAW)])
        with patch.object(archive, "api", side_effect=[draft, release(str(DAY))]) as api, \
             patch.object(archive, "gh", return_value=RAW) as gh, patch.object(archive, "fetch_apple") as fetch:
            archive.publish("example/repo", DAY, draft, None, self.folder)
            fetch.assert_not_called()
            self.assertEqual(gh.call_count, 1)
            self.assertEqual((self.folder / archive.CSV_NAME).read_bytes(), RAW)
            self.assertEqual(api.call_args.args[1], "PATCH")
            self.assertFalse(api.call_args.kwargs["draft"])

    def test_no_publication_if_upload_failed_verification(self):
        draft = release(str(DAY), True)
        with patch.object(archive, "api", return_value=draft) as api, patch.object(archive, "gh"), \
             patch.object(archive, "fetch_apple", side_effect=lambda p: p.write_bytes(RAW)):
            with self.assertRaisesRegex(ValueError, "草稿附件校验失败"):
                archive.publish("example/repo", DAY, draft, None, self.folder)
            self.assertEqual(api.call_count, 1)

    def test_same_data_still_archived_on_a_new_day(self):
        previous = release("2026-01-01", assets=[asset(RAW)])
        draft = release(str(DAY), True)
        uploaded = release(str(DAY), True, [asset(RAW)])
        with patch.object(archive, "api", side_effect=[draft, uploaded, release(str(DAY))]) as api, \
             patch.object(archive, "gh", return_value=RAW), patch.dict(os.environ, {"GITHUB_SHA": "abc"}), \
             patch.object(archive, "fetch_apple", side_effect=lambda p: p.write_bytes(RAW)):
            archive.publish("example/repo", DAY, None, previous, self.folder)
            self.assertIn("无变化", api.call_args.kwargs["body"])
            self.assertEqual(api.call_args_list[0].kwargs["tag_name"], str(DAY))
            self.assertFalse((self.folder / archive.DIFF_NAME).exists())
