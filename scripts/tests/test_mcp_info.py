# -*- coding: utf-8 -*-
"""MCP info contract: у агента ровно два инструмента — segment_german и health_check.

Агент в другом проекте видит только MCP-сервер; валидатор, регресс, паспорт правила и
синтаксический разбор — артефакты разработки, в поверхности сервера им не место. Текст для
агента — generic: без имён библиотек, версий правила и проектных внутренностей. Тест
stdlib-only (AST, без импорта mcp/stanza) — идёт в дешёвом CI-джобе.

Запуск: python -m unittest discover -s scripts/tests -p "test_*.py"
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "MCP-chunk-cutter-ppl-de" / "server.py"
EXPECTED_TOOLS = {"segment_german", "health_check"}
SENTENCE_KEYS = {"input_index", "text", "blocks", "word_counts"}
TOP_KEYS = {"sentences", "normalized"}
HEALTH_KEYS = {"ok", "notes"}
# Внутренности проекта и реализация, которых не должно быть в тексте для агента.
LEAKS = ("RULE_ROOT", "config.json", "C:\\", "D:\\", "config_hash", "rule_version",
         "Stanza", "V4", "pipeline", "норматив", "tokenize")


def _tool_call_name(node: ast.AST) -> str | None:
    """Имя инструмента из `_async_tool("name", ...)` / `@_async_tool("name", ...)`."""
    if not isinstance(node, ast.Call):
        return None
    fn = node.func
    label = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
    if label != "_async_tool":
        return None
    arg = node.args[0] if node.args else None
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return arg.value
    return None


def _module_str(tree: ast.Module, name: str) -> str | None:
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id == name):
            try:
                return ast.literal_eval(node.value)
            except Exception:  # noqa: BLE001 — не литерал (например, f-строка)
                return None
    return None


def _dict_keys_in(fn: ast.FunctionDef) -> list[set]:
    keys = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Dict):
            keys.append({k.value for k in node.keys if isinstance(k, ast.Constant)})
    return keys


class McpInfoContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = ast.parse(SERVER.read_text(encoding="utf-8"))

    def test_exactly_two_tools(self):
        """Агент видит только segment_german и health_check — без артефактов разработки."""
        names = [n for n in (_tool_call_name(x) for x in ast.walk(self.tree)) if n]
        self.assertEqual(sorted(names), sorted(EXPECTED_TOOLS),
                         "поверхность MCP-сервера должна быть ровно {segment_german, health_check}")

    def test_descriptions_are_short_and_generic(self):
        """Описание — единственная инструкция агента: короткая первая фраза, без внутренностей."""
        for const in ("_SEGMENT_DESC", "_HEALTH_DESC"):
            with self.subTest(const=const):
                text = _module_str(self.tree, const)
                self.assertTrue(text and text.strip(), f"{const}: пустое описание")
                first = text.split("\n")[0].strip()
                self.assertLessEqual(len(first), 100, f"{const}: первая фраза длиннее 100 символов")
                for leak in LEAKS:
                    self.assertNotIn(leak, text, f"{const}: описание протаскивает внутренность {leak!r}")

    def test_instructions_are_short(self):
        text = _module_str(self.tree, "_INSTRUCTIONS")
        self.assertTrue(text and text.strip(), "нет _INSTRUCTIONS")
        self.assertLessEqual(len(text), 300, "instructions разрослись — агенту нужен минимум")
        for tool in EXPECTED_TOOLS:
            self.assertIn(tool, text, f"instructions не упоминают {tool}")
        for leak in LEAKS:
            self.assertNotIn(leak, text)

    def test_segment_response_is_minimal(self):
        """Ответ segment_german: только {sentences: [{input_index, text, blocks, word_counts}],
        normalized}. Версии/пути/язык/счётчики — убраны: для нарезки не нужны."""
        fn = next((n for n in ast.walk(self.tree)
                   if isinstance(n, ast.FunctionDef) and n.name == "_segment_german_impl"), None)
        self.assertIsNotNone(fn, "нет _segment_german_impl")
        dict_keys = _dict_keys_in(fn)
        self.assertIn(SENTENCE_KEYS, dict_keys,
                      "запись предложения должна быть {input_index, text, blocks, word_counts}")
        self.assertIn(TOP_KEYS, dict_keys,
                      "ответ segment_german должен быть {sentences, normalized}")

    def test_health_response_is_minimal(self):
        """health_check возвращает ровно {ok, notes}: без offline, версий и путей."""
        fn = next((n for n in ast.walk(self.tree)
                   if isinstance(n, ast.FunctionDef) and n.name == "_health_check_impl"), None)
        self.assertIsNotNone(fn, "нет _health_check_impl")
        self.assertIn(HEALTH_KEYS, _dict_keys_in(fn),
                      "ответ health_check должен быть {ok, notes}")


if __name__ == "__main__":
    unittest.main()
