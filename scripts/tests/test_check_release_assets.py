# -*- coding: utf-8 -*-
"""Тесты гейта check_release_assets: решение «ждать/не ждать» (#88 follow-up).

Покрывают ветки, которые иначе проверяются только вручную/в CI:
  * tag_state: тег есть (200), тега нет (404), API/сеть не ответили (None);
  * wait_for_release: immediate, публикация со второй попытки, in_flight=False
    (без ожидания), истечение grace, ошибка fetch.

Сеть и gh не используются: gh_json/fetch подменяются.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import check_release_assets as C  # noqa: E402


class TagStateTest(unittest.TestCase):
    def test_tag_present(self):
        with mock.patch.object(C, "gh_json", return_value={"ref": "refs/tags/v1"}):
            self.assertIs(C.tag_state("o/r", "v1"), True)

    def test_tag_absent_404(self):
        for msg in ("gh: Not Found (HTTP 404)", "HTTP 404: Not Found", "not found"):
            with self.subTest(msg=msg):
                with mock.patch.object(C, "gh_json", side_effect=RuntimeError(msg)):
                    self.assertIs(C.tag_state("o/r", "v1"), False)

    def test_api_unknown_is_none(self):
        with mock.patch.object(C, "gh_json", side_effect=RuntimeError("dial tcp: connection refused")):
            self.assertIsNone(C.tag_state("o/r", "v1"))


class Clock:
    def __init__(self) -> None:
        self.t = 0.0
        self.slept: list[int] = []

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: int) -> None:
        self.slept.append(seconds)
        self.t += seconds


class WaitForReleaseTest(unittest.TestCase):
    def _wait(self, releases, grace, in_flight=True, poll=20, error=None):
        clock = Clock()
        notes: list[str] = []
        seq = list(releases)

        def fetch():
            if error is not None:
                raise RuntimeError(error)
            return seq.pop(0) if len(seq) > 1 else seq[0]

        release, attempts, reason = C.wait_for_release(
            fetch, "v1", grace, poll, in_flight,
            now=clock.now, sleep=clock.sleep,
            note=lambda a, r, p: notes.append(f"{a}:{r}"))
        return release, attempts, reason, clock, notes

    def test_immediate_when_latest_matches(self):
        release, attempts, _, clock, notes = self._wait([{"tag": "v1"}], grace=600)
        self.assertEqual(release["tag"], "v1")
        self.assertEqual(attempts, 1)
        self.assertEqual(clock.slept, [])
        self.assertEqual(notes, [])

    def test_waits_until_published(self):
        release, attempts, _, clock, notes = self._wait(
            [{"tag": "v0"}, {"tag": "v0"}, {"tag": "v1"}], grace=600)
        self.assertEqual(release["tag"], "v1")
        self.assertEqual(attempts, 3)
        self.assertEqual(clock.slept, [20, 20])
        self.assertEqual(len(notes), 2)

    def test_no_tag_means_no_wait(self):
        release, attempts, _, clock, _ = self._wait([{"tag": "v0"}], grace=600, in_flight=False)
        self.assertEqual(release["tag"], "v0")
        self.assertEqual(attempts, 1)
        self.assertEqual(clock.slept, [])

    def test_grace_deadline(self):
        release, attempts, reason, clock, _ = self._wait([{"tag": "v0"}], grace=10, poll=20)
        self.assertEqual(release["tag"], "v0")
        self.assertEqual(attempts, 2)
        self.assertEqual(clock.slept, [20])
        self.assertIn("latest='v0'", reason)

    def test_fetch_error_is_reported(self):
        release, attempts, reason, clock, _ = self._wait([{"tag": "v0"}], grace=0, error="403")
        self.assertIsNone(release)
        self.assertEqual(attempts, 1)
        self.assertEqual(clock.slept, [])
        self.assertEqual(reason, "403")


if __name__ == "__main__":
    unittest.main()
