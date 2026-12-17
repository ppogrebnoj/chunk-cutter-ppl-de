# -*- coding: utf-8 -*-
"""mcp_probe.py — проверить MCP-сервер по stdio без MCP-клиента.

Сервер проверяется так же, как его увидит клиент (initialize → tools/list → вызовы), но
не нужен запущенный клиент и его перезапуск. Полезно на новой машине и в CI.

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
# Таймаут на ОДИН вызов инструмента. pipeline_info поднимает пайплайн Stanza (torch + stanza +
# HF-кэш), и на сетевой/VMware-шаре это 65–135 с вместо ~6 с на локальном диске (installer/INSTALL.md §4).
# Дефолт MCP-клиента для such вызова — секунды, поэтому проба падала с ExceptionGroup именно на
# pipeline_info: «сервер не ответил», хотя сервер был жив (замер 20.11: шаг стартовал, но не уложился).
READ_TIMEOUT_S = float(os.environ.get("MCP_PROBE_TIMEOUT", "300"))
NEED = {"parse_german", "pipeline_info", "segment_german", "check_segmentation",
        "rule_self_test", "rule_info"}
SENT = "Ich habe bei der Firma gearbeitet."
BLOCKS = ["Ich habe", "bei der Firma gearbeitet."]


def _snippet(description: str) -> str:
    """Первая фраза описания — её клиент (Pi) показывает в каталоге инструментов (<= 100)."""
    text = " ".join((description or "").split())
    cut = next((i for i, ch in enumerate(text) if ch in ".!?"), -1)
    return text[:cut + 1] if cut > 0 else text


async def _checks(s, report: dict, bad: list[str]) -> None:
    """Те же шаги, что делает клиент: handshake, список инструментов, вызовы."""
    info = await s.initialize()
    tools = (await s.list_tools()).tools
    names = sorted(t.name for t in tools)
    report["server"] = f"{info.serverInfo.name} {info.serverInfo.version}"
    report["tools"] = names
    if not NEED.issubset(names):
        bad.append("нет инструментов: " + ", ".join(sorted(NEED - set(names))))

    # Агент видит только MCP-сервер: описание каждого инструмента — его единственная инструкция
    report["descriptions"] = {t.name: len(t.description or "") for t in tools}
    for t in tools:
        first = _snippet(t.description or "")
        if not first.strip():
            bad.append(f"{t.name}: пустое описание — агенту неоткуда узнать, что делает инструмент")
        elif len(first) > 100:
            bad.append(f"{t.name}: первая фраза описания длиннее 100 символов — Pi обрежет её в каталоге")

    d = json.loads((await s.call_tool("pipeline_info", {})).content[0].text)
    report["pipeline"] = {k: d.get(k) for k in ("rule_registered", "offline", "model_dir")}
    report["pipeline"]["torch"] = d.get("versions", {}).get("torch")
    report["pipeline"]["updates"] = d.get("updates", {}).get("available")
    if not d.get("rule_registered"):
        bad.append("правило не подключено: проверь RULE_ROOT в конфиге клиента (installer/INSTALL.md §5)")
    if not d.get("offline"):
        bad.append("pipeline не офлайн: модель берётся не из локального кэша")

    g = json.loads((await s.call_tool("rule_self_test", {})).content[0].text)
    report["gate_passed"] = g.get("gate_passed")
    if not g.get("gate_passed"):
        bad.append("rule_self_test: гейт правила не пройден")

    seg = json.loads((await s.call_tool("segment_german", {"text": SENT})).content[0].text)
    report["blocks"] = seg.get("blocks_total")
    report["block_texts"] = (seg.get("sentences") or [{}])[0].get("blocks")
    if seg.get("blocks_total") != 2:
        bad.append(f"segment_german: ожидаем 2 блока, получено {seg.get('blocks_total')}")

    items = json.dumps([{"sentence": SENT, "blocks": BLOCKS}], ensure_ascii=False)
    cs = json.loads((await s.call_tool("check_segmentation", {"items": items})).content[0].text)
    report["judge"] = cs.get("all_compliant")
    if not cs.get("all_compliant"):
        v = (cs.get("results") or [{}])[0].get("violations")
        bad.append("check_segmentation: эталонная разметка не compliant — "
                   + json.dumps(v, ensure_ascii=False))

    # Агент без проекта узнаёт правило и коды только отсюда: summary (правило словами)
    # и codes (легенда кодов ответа судьи) обязательны в паспорте правила.
    ri = json.loads((await s.call_tool("rule_info", {})).content[0].text)
    codes = ri.get("codes") or {}
    report["rule_info"] = {"summary": bool(ri.get("summary")),
                           "codes": sorted(k for k, v in codes.items() if v)}
    if not (isinstance(ri.get("summary"), str) and ri["summary"].strip()):
        bad.append("rule_info: нет summary — агенту неоткуда узнать правило словами")
    for bucket in ("violations", "warnings", "penalties"):
        if not codes.get(bucket):
            bad.append(f"rule_info: в codes нет раздела {bucket} — коды ответа судьи не объяснены")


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

    report: dict = {"server": None, "tools": [], "descriptions": {}, "pipeline": {},
                    "gate_passed": None, "blocks": None, "judge": None, "rule_info": {}}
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
        p = report["pipeline"]
        print(f"правило: {p.get('rule_registered')} · офлайн: {p.get('offline')} · "
              f"torch: {p.get('torch')} · обновления: {p.get('updates')}")
        print(f"гейт правила: {report['gate_passed']} · судья: {report['judge']} · "
              f"блоков в пробе: {report['blocks']} · {report.get('block_texts')}")
        print(f"описания инструментов: {report.get('descriptions')} · "
              f"rule_info: {report.get('rule_info')}")
        for b in report["problems"]:
            print("ПЛОХО:", b)
        print("ИТОГ:", "MCP живой" if report["ok"] else "MCP нездоров")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
