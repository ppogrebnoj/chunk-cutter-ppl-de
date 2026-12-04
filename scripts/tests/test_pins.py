# -*- coding: utf-8 -*-
"""Тесты report-only режима pins.py и hash-gating отчёта в issue.

Запуск: python -m unittest discover -s scripts/tests -p 'test_pins*.py'
Сеть не используется: fetch_release подменяется фикстурой.
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "installer" / "install_tools"))
import pins  # noqa: E402
import deps_watch_issue as D  # noqa: E402

# Канарейка динамическая (issue #60, Э1): число позиций и версии читаются из
# requirements/lock, а не хардкодятся — bump зависимостей не требует правки теста.
# Смысл «отчёт покрывает все позиции lock» сохраняется (TestReport).
LOCK_PINS = pins.P.parse_pins(pins.P.LOCK)
DIRECT_PINS = pins.P.parse_pins()
N_LOCK = len(LOCK_PINS)
# Пакет, которому имитируем обновление: берём из lock, версию не хардкодим.
BUMP_PKG = "PyYAML" if "PyYAML" in LOCK_PINS else sorted(LOCK_PINS)[0]


def _newer(ver: str) -> str:
    """Более новая версия: увеличиваем последний числовой компонент."""
    parts = ver.split(".")
    if parts[-1].isdigit():
        parts[-1] = str(int(parts[-1]) + 1)
    else:
        parts[-1] += "1"
    return ".".join(parts)


BUMP_VER = _newer(LOCK_PINS[BUMP_PKG])


def fake_fetch(pkg, ver=None, cache=None):
    """Все пакеты — с колёсами py3-none-any; BUMP_PKG имеет новую версию."""
    current = LOCK_PINS.get(pkg, "1.0.0")
    version = ver or (BUMP_VER if pkg == BUMP_PKG else current)
    return {"version": version, "files": [f"{pkg}-{version}-py3-none-any.whl"]}


def offline_fetch(pkg, ver=None, cache=None):
    return {"error": "PyPI недоступен (тест)"}


class TestLockParsing(unittest.TestCase):
    def test_lock_positions_are_dynamic(self):
        # Канарейка: число позиций берётся из lock, не хардкодится. Покрытие
        # отчётом всех позиций проверяется в TestReport.
        self.assertGreater(N_LOCK, 0)
        self.assertEqual(N_LOCK, len(pins.P.parse_pins(pins.P.LOCK)))
        self.assertIn("platformdirs", LOCK_PINS)
        self.assertIn(BUMP_PKG, LOCK_PINS)
        self.assertGreaterEqual(N_LOCK, len(DIRECT_PINS))
        for pkg, ver in LOCK_PINS.items():
            self.assertTrue(ver, pkg)

    def test_direct_pins_read_from_requirements(self):
        # Версии прямых пинов читаются из requirements.txt, не хардкодятся.
        self.assertEqual(DIRECT_PINS, pins.P.parse_pins(pins.P.REQS))
        self.assertIn("stanza", DIRECT_PINS)
        self.assertIn("torch", DIRECT_PINS)


class TestReport(unittest.TestCase):
    def test_report_covers_all_lock_positions(self):
        with mock.patch.object(pins, "fetch_release", side_effect=fake_fetch):
            report = pins.build_report({})
        self.assertEqual(len(report["packages"]), N_LOCK)
        self.assertTrue(report["pypi_available"])
        self.assertEqual(report["wheel_contract"]["status"], "ok")
        self.assertEqual(report["wheel_contract"]["python"], f"3.{pins.P.REQUIRED_MINOR}")
        rows = {r["package"]: r for r in report["packages"]}
        self.assertEqual(rows[BUMP_PKG]["latest"], BUMP_VER)
        self.assertEqual(rows[BUMP_PKG]["status"], "есть новее")
        self.assertEqual(rows["platformdirs"]["latest"], LOCK_PINS["platformdirs"])
        self.assertEqual(rows["stanza"]["status"], "актуально")

    def test_markdown_and_json_formats(self):
        with mock.patch.object(pins, "fetch_release", side_effect=fake_fetch):
            report = pins.build_report({}, "https://github.com/o/r/actions/runs/1")
        md = pins.report_markdown(report)
        self.assertIn(f"| {BUMP_PKG} | {LOCK_PINS[BUMP_PKG]} | {BUMP_VER} | yes | есть новее |", md)
        self.assertIn("| platformdirs |", md)
        self.assertIn("actions/runs/1", md)
        rows = [ln for ln in md.splitlines() if ln.startswith("| ")]
        self.assertEqual(len(rows) - 1, N_LOCK)  # минус заголовок таблицы
        blob = json.dumps(report, ensure_ascii=False)
        self.assertIn('"fingerprint"', blob)
        self.assertIn('"as_of"', blob)

    def test_offline_is_not_a_failure(self):
        with mock.patch.object(pins, "fetch_release", side_effect=offline_fetch), \
             redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            report = pins.build_report({})
            rc = pins.main(["--report", "--json"])
        self.assertFalse(report["pypi_available"])
        self.assertEqual(report["wheel_contract"]["status"], "unknown")
        self.assertTrue(all(r["status"] == "нет данных" for r in report["packages"]))
        self.assertEqual(rc, 0)

    def test_report_mode_never_writes_repository(self):
        with tempfile.TemporaryDirectory() as td:
            md, js = Path(td) / "a.md", Path(td) / "a.json"
            with mock.patch.object(pins, "fetch_release", side_effect=fake_fetch), \
                 mock.patch.object(pins, "_save_cache", side_effect=AssertionError("cache write")), \
                 mock.patch.object(pins, "write_snapshot", side_effect=AssertionError("snapshot write")):
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    rc = pins.main(["--report", "--out-md", str(md), "--out-json", str(js)])
            self.assertEqual(rc, 0)
            self.assertTrue(md.exists() and js.exists())
            self.assertEqual(len(json.loads(js.read_text(encoding="utf-8"))["packages"]), N_LOCK)


class TestWheelTags(unittest.TestCase):
    def test_stable_abi_and_free_threaded(self):
        files = [
            "hf_xet-1.8.0-cp38-abi3-win_amd64.whl",
            "cryptography-50.0.2-cp315-abi3.abi3t-win_amd64.whl",
            "torch-2.15.0-cp314-cp314t-win_amd64.whl",
        ]
        info = pins.wheel_info(files)
        self.assertEqual(pins.supports(info, "3.15"), "yes")
        self.assertEqual(info["wheels"][0], ("cp38", "abi3", "win_amd64"))


class TestHashGating(unittest.TestCase):
    def test_fingerprint_ignores_as_of_and_run(self):
        with mock.patch.object(pins, "fetch_release", side_effect=fake_fetch):
            a = pins.build_report({}, "run-1")
            b = pins.build_report({}, "run-2")
        self.assertEqual(a["fingerprint"], b["fingerprint"])

    def test_fingerprint_changes_with_latest(self):
        with mock.patch.object(pins, "fetch_release", side_effect=fake_fetch):
            a = pins.build_report({})
        with mock.patch.object(pins, "fetch_release", side_effect=lambda p, v=None, c=None: {
            "version": "9.9.9" if v is None and p == "PyYAML" else (v or "1.0.0"),
            "files": [f"{p}-1.0.0-py3-none-any.whl"],
        }):
            b = pins.build_report({})
        self.assertNotEqual(a["fingerprint"], b["fingerprint"])

    def test_issue_markers_and_gating(self):
        body = "Заголовок\n\n" + D.START + "\nстарый отчёт\n" + D.END + \
               "\n<!-- deps-fingerprint:abc123 -->\n\nПодвал\n"
        self.assertFalse(D.fingerprint_changed(body, "abc123"))
        self.assertTrue(D.fingerprint_changed(body, "def456"))
        new = D.replace_report(body, "новый отчёт", "def456")
        self.assertIn(D.START, new)
        self.assertIn("новый отчёт", new)
        self.assertIn("<!-- deps-fingerprint:def456 -->", new)
        self.assertIn("Заголовок", new)
        self.assertIn("Подвал", new)
        self.assertNotIn("старый отчёт", new)
        self.assertFalse(D.fingerprint_changed(new, "def456"))
        fresh = D.replace_report("", "отчёт", "aaa111")
        self.assertTrue(fresh.startswith(D.START))


SNAPSHOT = pins.P.ROOT / "installer" / "deps-snapshot.json"


class TestDepsSnapshot(unittest.TestCase):
    """Коммитнутый снимок для MCP-сервера не должен молча расходиться с requirements.txt."""

    def test_snapshot_matches_direct_pins(self):
        snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        packages = snap.get("packages") or {}
        self.assertEqual(set(packages), set(DIRECT_PINS),
                         "набор пакетов снимка != прямые пины requirements.txt")
        for name, version in DIRECT_PINS.items():
            self.assertEqual(packages[name].get("current"), version,
                             f"{name}: снимок {packages[name].get('current')} != requirements {version}")
            self.assertIn("latest", packages[name], f"{name}: нет поля latest")

    def test_snapshot_schema(self):
        snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        self.assertEqual(snap.get("python"), "3.15")
        self.assertRegex(snap.get("as_of", ""), r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        models = snap.get("models") or {}
        self.assertIsInstance(models.get("pack_ok"), bool, "models.pack_ok должен быть bool")


if __name__ == "__main__":
    unittest.main()
