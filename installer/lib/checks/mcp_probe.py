# -*- coding: utf-8 -*-
"""mcp_probe.py — проверить MCP-сервер по stdio без MCP-клиента.

Сервер проверяется так же, как его увидит клиент (initialize → tools/list → вызовы), но
не нужен запущенный клиент и его перезапуск. Полезно на новой машине и в CI.

Контракт поверхности: у агента ровно два инструмента — segment_german (нарезает текст на
блоки) и health_check (статус: работает ли инструмент). Всё остальное — артефакты
разработки в CLI/CI и агенту не показывается.

Запуск из корня проекта:
    python scripts\\run_checks.py --check mcp_probe
    python scripts\\run_checks.py --check mcp_probe --json

Коды выхода: 0 всё в порядке · 1 что-то не так (напечатано что) · 2 в этом python нет пакета mcp.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]   # installer/lib/checks -> корень проекта
SERVER = ROOT / "MCP-chunk-cutter-ppl-de" / "server.py"
LOG = ROOT / "MCP-chunk-cutter-ppl-de" / "server.log"
# Таймаут на ОДИН вызов инструмента. Первый вызов поднимает пайплайн Stanza (torch + stanza +
# HF-кэш), и на сетевой/VMware-шаре это 65–135 с вместо ~6 с на локальном диске (installer/INSTALL.md §4).
# Дефолт MCP-клиента для такого вызова — секунды, поэтому проба падала с ExceptionGroup именно на
# первом вызове: «сервер не ответил», хотя сервер был жив (замер 20.11: шаг стартовал, но не уложился).
READ_TIMEOUT_S = float(os.environ.get("MCP_PROBE_TIMEOUT", "300"))
NEED = {"segment_german", "health_check"}
SENT = "Ich habe bei der Firma gearbeitet."
BLOCKS = ["Ich habe", "bei der Firma gearbeitet."]


def _snippet(description: str) -> str:
    """Первая фраза описания — короткий сниппет для каталога инструментов (<= 100)."""
    text = " ".join((description or "").split())
    cut = next((i for i, ch in enumerate(text) if ch in ".!?"), -1)
    return text[:cut + 1] if cut > 0 else text


async def _checks(s, report: dict, bad: list[str]) -> None:
    """Те же шаги, что делает клиент: handshake, список инструментов, два вызова."""
    info = await s.initialize()
    tools = (await s.list_tools()).tools
    names = sorted(t.name for t in tools)
    report["server"] = f"{info.serverInfo.name} {info.serverInfo.version}"
    report["tools"] = names
    if set(names) != NEED:
        bad.append("набор инструментов не совпадает с контрактом: нужно "
                   + ", ".join(sorted(NEED)) + "; есть " + ", ".join(names))

    # Агент видит только MCP-сервер: описание — его единственная инструкция к инструменту
    report["descriptions"] = {t.name: len(t.description or "") for t in tools}
    for t in tools:
        first = _snippet(t.description or "")
        if not first.strip():
            bad.append(f"{t.name}: пустое описание — агенту неоткуда узнать, что делает инструмент")
        elif len(first) > 100:
            bad.append(f"{t.name}: первая фраза описания длиннее 100 символов — "
                       "в каталоге инструментов она обрежется")

    d = json.loads((await s.call_tool("health_check", {})).content[0].text)
    report["health"] = {k: d.get(k) for k in ("ok", "notes")}
    if set(d) != {"ok", "notes"}:
        bad.append(f"health_check: в ответе лишние/недостающие поля: {sorted(d)}")
    if not d.get("ok"):
        bad.append("health_check: инструмент не готов — "
                   + json.dumps(d.get("notes"), ensure_ascii=False))

    seg = json.loads((await s.call_tool("segment_german", {"text": SENT})).content[0].text)
    if set(seg) != {"sentences", "normalized"}:
        bad.append(f"segment_german: лишние/недостающие поля ответа: {sorted(seg)}")
    sent0 = (seg.get("sentences") or [{}])[0]
    report["blocks"] = sent0.get("blocks")
    report["normalized"] = seg.get("normalized")
    if report["blocks"] != BLOCKS:
        bad.append(f"segment_german: ожидались блоки {BLOCKS}, получено {report['blocks']}")
    if set(sent0) != {"input_index", "text", "blocks", "word_counts"}:
        bad.append(f"segment_german: поля предложения не по контракту: {sorted(sent0)}")
    if not isinstance(report["normalized"], list):
        bad.append("segment_german: нет списка normalized")


def _env() -> dict:
    env = dict(os.environ)
    # Зонд всегда работает с контрактным каталогом, независимо от env вызывающего:
    # временный/чужой путь ломает depparse, а старый дефолт Stanza не является контрактом.
    env.update({"RULE_ROOT": str(ROOT / "rule"), "PYTHONUTF8": "1",
                "STANZA_RESOURCES_DIR": str(ROOT / ".stanza" / "models")})
    return env


def _probe() -> dict:
    """Один запуск сервера как клиента. Никто не обязан выживать: падение = пункт в problems."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    report: dict = {"server": None, "tools": [], "descriptions": {}, "health": {},
                    "blocks": None, "normalized": None}
    bad: list[str] = []
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)], env=_env())

    async def go() -> None:
        async with stdio_client(params) as (read, write):
            # без явного таймаута медленный диск = «сервер не ответил» на живом сервере
            async with ClientSession(read, write,
                                     read_timeout_seconds=datetime.timedelta(seconds=READ_TIMEOUT_S)) as s:
                await _checks(s, report, bad)

    try:
        asyncio.run(go())
    except Exception as e:  # noqa: BLE001
        # ExceptionGroup от anyio неинформативен сам по себе: показываем вложенные причины
        causes = []
        stack = [e]
        while stack:
            cur = stack.pop()
            if isinstance(cur, BaseExceptionGroup):
                stack.extend(cur.exceptions)
            elif cur is not e:
                causes.append(f"{type(cur).__name__}: {cur}")
        detail = "; ".join(causes[:3]) if causes else str(e)
        bad.append(f"сервер не ответил ({type(e).__name__}) — {detail}; "
                   f"ждали до {READ_TIMEOUT_S:.0f} с на вызов; смотри {LOG.name} и installer/INSTALL.md §5")
    report["ok"] = not bad
    report["problems"] = bad
    return report


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    try:
        report = _probe()
    except ImportError as e:
        print(f"нет пакета mcp в этом python ({sys.executable}): {e}\n"
              "поставьте зависимости тем же интерпретатором: python -m pip install -r installer/requirements.txt\n"
              "(в режиме .venv — .venv\\Scripts\\python.exe installer\\lib\\checks\\mcp_probe.py)")
        return 2

    if "--json" in sys.argv[1:]:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print("сервер :", report["server"])
        print("инструменты:", ", ".join(report["tools"]))
        p = report["health"]
        print(f"health_check: ok={p.get('ok')} · notes: {p.get('notes')}")
        print(f"блоки в пробе: {report['blocks']} · normalized: {report.get('normalized')}")
        print(f"описания инструментов: {report.get('descriptions')}")
        for b in report["problems"]:
            print("ПЛОХО:", b)
        print("ИТОГ:", "MCP живой" if report["ok"] else "MCP нездоров")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
