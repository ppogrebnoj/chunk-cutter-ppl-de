# -*- coding: utf-8 -*-
"""Docs-контракт (issue #60, Э1): обещания в документах соответствуют коду.

Три группы проверок:
  (а) имена проверок в командах docs валидны КОНТЕКСТНО (не union):
      `run_checks.py --check X` -> X в manifest.checks; `-Check X` -> X в реестре flags;
  (б) пути из код-спанов docs существуют (allowlist плейсхолдеров и .tmp-артефактов);
  (в) удалённые обещания не возвращаются в дерево.

Э2 (#61) и Э3 (#62) очистили docs/код: PENDING пуст, FORBIDDEN-страж активен
и охраняет от возврата удалённых обещаний.
Stdlib, без сети и моделей. Запуск: unittest discover -s scripts/tests -p "test_*.py".
"""
from __future__ import annotations

import json
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Э8 (#87): все пользовательские документы, а не только README/INSTALL (как было в #60).
DOCS = [
    "README.md", "installer/INSTALL.md",
    "MCP-chunk-cutter-ppl-de/README.md", "bench/README.md",
    "docs/merge-gate.md", "RULE.md", "SPEC.md", "QUESTIONS.md",
]

MANIFEST_NAMES = {c["name"] for c in json.loads(
    (ROOT / "installer" / "lib" / "checks" / "manifest.json").read_text(encoding="utf-8"))["checks"]}
REGISTRY_CHECKS = set(json.loads(
    (ROOT / "docs" / "flags.json").read_text(encoding="utf-8"))["checks"])

# --- Э2 (#61) и Э3 (#62) очистили docs/код; PENDING пуст. ---
# (а) run_checks --check вне manifest: нет.
PENDING_CHECK = set()
# (б) несуществующие пути-шимы в код-спанах: нет.
PENDING_PATH = set()
# (в) удалённые обещания не должны возвращаться. FORBIDDEN — полный список стража;
#     PENDING_PROMISE — расположения, легальные до очистки (после Э3 пусто).
FORBIDDEN_PROMISE = ["python.cmd", "use.ps1", "--self-test", "validator_v3", "--soft-models"]
PENDING_PROMISE = {}
# Легальные использования (не ложные обещания): --self-test в normalize реализован.
LEGIT = {"--self-test": {"rule/normalize.py"}}

SKIP_DIRS = {".git", ".venv", ".tmp", ".stanza", ".qwen", "__pycache__", "node_modules"}
TEXT_EXT = {".md", ".py", ".ps1", ".json", ".cmd", ".txt", ".yml", ".yaml"}


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8-sig")


# Э8 (#87): расширение DOCS не должно быть вакуумным. Для документов без
# `-Check`/`--check` и `./path`-токенов фиксируем ключевые entrypoints: документ
# обязан упоминать существующий файл. Список намеренно маленький и явный.
ENTRYPOINTS = {
    "MCP-chunk-cutter-ppl-de/README.md": ["scripts/unpack_models.py", "MCP-chunk-cutter-ppl-de\\server.py"],
    "bench/README.md": ["bench/build_sets.py"],
    "docs/merge-gate.md": ["scripts/merge_gate.py"],
    "RULE.md": ["rule/validator.py", "rule/segment.py"],
    "SPEC.md": ["rule/config.json", "MCP-chunk-cutter-ppl-de/server.py"],
    "QUESTIONS.md": ["data/MARKUP_51.md", "bench/build_sets.py"],
}
# Пути с обратным слэшем сверяем с диском после нормализации.
def _fs_path(token: str) -> str:
    return token.replace("\\", "/")


class DocsContractTest(unittest.TestCase):
    def test_key_entrypoints_exist(self):
        for rel, paths in ENTRYPOINTS.items():
            text = _read(rel)
            for path in paths:
                with self.subTest(doc=rel, path=path):
                    self.assertTrue((ROOT / _fs_path(path)).exists(), f"{path} не существует")
                    self.assertIn(path, text, f"{rel}: entrypoint {path} не упомянут")

    def test_check_names_are_contextual(self):
        run_re = re.compile(r"run_checks\.py\s+--check\s+(\w+)")
        flag_re = re.compile(r"-Check\s+(\w+)")
        for rel in DOCS:
            text = _read(rel)
            for name in run_re.findall(text):
                with self.subTest(doc=rel, cmd="run_checks", name=name):
                    self.assertTrue(name in MANIFEST_NAMES or (rel, name) in PENDING_CHECK,
                                    f"{rel}: run_checks --check {name} нет в manifest.checks")
            for name in flag_re.findall(text):
                with self.subTest(doc=rel, cmd="-Check", name=name):
                    self.assertIn(name, REGISTRY_CHECKS,
                                  f"{rel}: -Check {name} нет в реестре flags.checks")

    def test_code_span_paths_exist(self):
        path_re = re.compile(r"\.[\\/][^\s`'\"()]+\.(?:ps1|cmd|py)\b")
        fence_re = re.compile(r"```.*?```", re.S)
        inline_re = re.compile(r"`([^`\n]+)`")
        for rel in DOCS:
            text = _read(rel)
            spans = fence_re.findall(text) + inline_re.findall(fence_re.sub("", text))
            for span in spans:
                for token in path_re.findall(span):
                    name = token.replace("\\", "/").rsplit("/", 1)[-1]
                    if name in PENDING_PATH or "<" in token or ".tmp" in token:
                        continue
                    target = ROOT / token[2:].replace("\\", "/")
                    with self.subTest(doc=rel, path=token):
                        self.assertTrue(target.exists(), f"{rel}: путь {token} не существует")

    def test_removed_promises_do_not_return(self):
        hits = {tok: [] for tok in FORBIDDEN_PROMISE}
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            rel_dir = os.path.relpath(dirpath, ROOT).replace("\\", "/")
            if rel_dir.startswith("scripts/tests") or rel_dir.startswith("bench/cache"):
                dirnames[:] = []
                continue
            for fn in filenames:
                if Path(fn).suffix not in TEXT_EXT and fn != ".gitignore":
                    continue
                rel = fn if rel_dir == "." else rel_dir + "/" + fn
                try:
                    text = (Path(dirpath) / fn).read_text(encoding="utf-8-sig", errors="replace")
                except OSError:
                    continue
                for tok in hits:
                    if tok in text and rel not in (PENDING_PROMISE.get(tok, set()) | LEGIT.get(tok, set())):
                        hits[tok].append(rel)
        for tok, files in hits.items():
            with self.subTest(promise=tok):
                self.assertEqual(files, [], f"обещание {tok!r} вернулось в: {files}")


if __name__ == "__main__":
    unittest.main()
