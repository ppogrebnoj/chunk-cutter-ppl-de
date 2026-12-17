# -*- coding: utf-8 -*-
"""MCP info contract: легенда кодов в server.py совпадает с кодами rule/validator.py.

Агент видит только MCP-сервер (описания инструментов, схемы аргументов, ответы), поэтому
легенда `_code_legend()` в server.py — единственное объяснение кодов `violations[].type`,
`warnings[].type`, `penalties[].type`, которые он получает от судьи. Тест стережёт
паритет без импорта mcp/stanza (stdlib, идёт в дешёвом CI-джобе).

Запуск: python -m unittest discover -s scripts/tests -p "test_*.py"
"""
from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "MCP-chunk-cutter-ppl-de" / "server.py"
VALIDATOR = ROOT / "rule" / "validator.py"
CONFIG = ROOT / "rule" / "config.json"

# Коды, которые сервер добавляет сам (validator их не возвращает).
SERVER_ONLY = {"violations": {"invalid_sentence"}}


def _validator_codes() -> dict[str, set[str]]:
    """Коды, которые validator.py кладёт в errors (violations), warnings и info (penalties)."""
    tree = ast.parse(VALIDATOR.read_text(encoding="utf-8"))
    out: dict[str, set[str]] = {"violations": set(), "warnings": set(), "penalties": set()}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        # add(errors, "CODE", ...) — жёсткие ошибки
        if (isinstance(f, ast.Name) and f.id == "add" and len(node.args) >= 2
                and isinstance(node.args[0], ast.Name) and node.args[0].id == "errors"
                and isinstance(node.args[1], ast.Constant)):
            out["violations"].add(node.args[1].value)
        # warnings.append({"code": "CODE", ...}) / info.append({"code": "CODE", ...})
        if (isinstance(f, ast.Attribute) and f.attr == "append"
                and isinstance(f.value, ast.Name) and f.value.id in ("warnings", "info")):
            bucket = "warnings" if f.value.id == "warnings" else "penalties"
            for arg in node.args:
                if isinstance(arg, ast.Dict):
                    for k, v in zip(arg.keys, arg.values):
                        if (isinstance(k, ast.Constant) and k.value == "code"
                                and isinstance(v, ast.Constant)):
                            out[bucket].add(v.value)
    return out


def _dict_keys(node: ast.Dict) -> set[str]:
    return {k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}


def _named_dict_keys(tree: ast.AST, name: str) -> set[str]:
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict)
                and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)):
            return _dict_keys(node.value)
    return set()


def _legend_keys() -> dict[str, set[str]]:
    """Ключи, которые реально попадут в rule_info().codes (из _code_legend)."""
    tree = ast.parse(SERVER.read_text(encoding="utf-8"))
    out: dict[str, set[str]] = {"violations": set(), "warnings": set(), "penalties": set()}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.FunctionDef) and node.name == "_code_legend"):
            continue
        for sub in ast.walk(node):
            if not (isinstance(sub, ast.Return) and isinstance(sub.value, ast.Dict)):
                continue
            for k, v in zip(sub.value.keys, sub.value.values):
                if not (isinstance(k, ast.Constant) and k.value in out):
                    continue
                if isinstance(v, ast.Dict):
                    out[k.value] |= _dict_keys(v)
                elif isinstance(v, ast.Name) and v.id == "penalties":
                    # penalties собирается в функции из _PENALTY_MEANINGS
                    out["penalties"] |= _named_dict_keys(tree, "_PENALTY_MEANINGS")
    return out


class McpInfoContractTest(unittest.TestCase):
    def test_validator_codes_are_in_legend(self):
        """Каждый код, который может вернуть судья, объяснён агенту в легенде."""
        emitted, legend = _validator_codes(), _legend_keys()
        for bucket in ("violations", "warnings", "penalties"):
            with self.subTest(bucket=bucket):
                self.assertTrue(emitted[bucket], "validator не отдал кодов — сломался разбор AST?")
                missing = emitted[bucket] - legend[bucket]
                self.assertEqual(missing, set(), f"коды {sorted(missing)} есть у судьи, "
                                                  f"но их нет в легенде server.py")
                extra = legend[bucket] - emitted[bucket] - SERVER_ONLY.get(bucket, set())
                self.assertEqual(extra, set(), f"легенда объясняет коды {sorted(extra)}, "
                                               f"которых validator.py не возвращает")

    def test_penalty_weights_map_to_legend_codes(self):
        """Ключи весов в config.json -> коды штрафов в легенде (одно соответствие)."""
        tree = ast.parse(SERVER.read_text(encoding="utf-8"))
        mapping = {}
        for node in ast.walk(tree):
            if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict)
                    and any(isinstance(t, ast.Name) and t.id == "_PENALTY_CODES"
                            for t in node.targets)):
                for k, v in zip(node.value.keys, node.value.values):
                    if isinstance(k, ast.Constant) and isinstance(v, ast.Constant):
                        mapping[k.value] = v.value
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))["segment"]["penalties"]
        self.assertTrue(mapping, "_PENALTY_CODES не найден в server.py")
        self.assertEqual(set(mapping), set(cfg), "веса config.json и _PENALTY_CODES разошлись")
        legend = _legend_keys()
        self.assertEqual(set(mapping.values()), legend["penalties"],
                         "коды штрафов _PENALTY_CODES и легенды разошлись")


if __name__ == "__main__":
    unittest.main()
