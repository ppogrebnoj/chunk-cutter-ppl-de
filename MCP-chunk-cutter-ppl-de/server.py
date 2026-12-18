#!/usr/bin/env python3
"""chunk-cutter-ppl-de MCP server (stdio).

Локальный MCP-сервер: нарезка немецкого текста на блоки (правило V4) на базе
Stanford Stanza 1.15.0 (CPU). Работает полностью офлайн: модели берутся из
контрактного каталога проекта <root>\\.stanza\\models
(переопределяется STANZA_RESOURCES_DIR), download_method=None — сеть не используется
и повторная загрузка не требуется.

Агент в другом проекте видит только этот сервер (файлов проекта у него нет), поэтому
поверхность минимальная: segment_german — нарезать текст на блоки; health_check —
проверить, что инструмент работает. Правило, валидатор, регресс и разметка — артефакты
разработки: они живут в <root>/rule и агенту не показываются.

Запуск:  python server.py
"""
from __future__ import annotations

import datetime
import functools
import hashlib
import importlib.util
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Annotated

import anyio
from pydantic import Field

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

# stdout должен оставаться чистым для MCP-протокола (stdio) и быть UTF-8
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

# ===================== логирование и версия сервера ==========================
_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_SERVER_LOG_FILE = os.path.join(_BASE_DIR, "server.log")
_MAX_LOG_SIZE = 2 * 1024 * 1024


# version.json — единственный источник текущей версии сервера.
def _get_server_version() -> str:
    try:
        with open(os.path.join(_BASE_DIR, "version.json"), "r", encoding="utf-8") as f:
            return str(json.load(f).get("server_version") or "dev")
    except Exception:  # noqa: BLE001
        return "dev"


def _log(msg: str) -> None:
    """Лог в файл (вращение при >2 МБ) + stderr. stdout остаётся чистым."""
    line = "%s %s\n" % (datetime.datetime.now().isoformat(timespec="seconds"), msg)
    try:
        if os.path.exists(_SERVER_LOG_FILE) and os.path.getsize(_SERVER_LOG_FILE) >= _MAX_LOG_SIZE:
            os.rename(_SERVER_LOG_FILE, _SERVER_LOG_FILE + ".1")
        with open(_SERVER_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:  # noqa: BLE001
        pass
    try:
        sys.stderr.write(line)
    except Exception:  # noqa: BLE001
        pass


def _run_tool(name: str, fn) -> dict:
    """Обёртка для инструмента: лог start/ok/error + время. Ответ — ровно то, что вернул fn:
    никаких служебных полей (пути, версии, статусы) в ответах агента нет."""
    _log("TOOL %s start" % name)
    t0 = time.perf_counter()
    try:
        res = fn()
    except Exception as exc:  # noqa: BLE001
        _log("TOOL %s ERROR %.1f ms: %s" % (name, (time.perf_counter() - t0) * 1000, str(exc)))
        raise
    _log("TOOL %s ok %.1f ms" % (name, (time.perf_counter() - t0) * 1000))
    return res


# ---------------------------------------------------------------------------
# ВАЖНО (замер 20.11): синхронный инструмент FastMCP вызывает
# `fn(**args)` ПРЯМО ВНУТРИ asyncio-петли (func_metadata.py: `return fn(...)`), без
# переноса в поток. Долгая синхронная работа блокирует event loop stdio-транспорта:
# сервер не читает stdin и не пишет ответ → клиент получает таймаут, хотя в server.log
# всё «висит на TOOL ... start».
#
# Замер на локальном диске (D:\KI_WORK): первый вызов (загрузка пайплайна Stanza) 27–40 с.
# Клиент ждёт initialize 8 с, а на вызов инструмента — секунды. Поэтому каждый
# инструмент — async-обёртка над `anyio.to_thread.run_sync`: пока поток считает, петля
# свободна и stdio продолжает работать.
def _async_tool(name: str, description: str):
    """Регистрирует синхронный `fn` как async-инструмент (работа в отдельном потоке)."""
    def deco(fn):
        @functools.wraps(fn)
        async def wrapper(**kwargs):
            return await anyio.to_thread.run_sync(functools.partial(fn, **kwargs))
        wrapper.__name__ = fn.__name__
        wrapper.__doc__ = fn.__doc__
        # Инструменты только читают (единственная запись — server.log): readOnlyHint
        return mcp.tool(name=name, description=description,
                        annotations=ToolAnnotations(readOnlyHint=True))(wrapper)
    return deco


LANGUAGE = "de"
PROCESSORS = "tokenize,mwt,pos,lemma,depparse"   # правило работает на зависимостях

# Нарезчик и его конфиг (rule/segment.py, rule/validator.py, rule/config.json) живут
# отдельно от сервера. Путь — переменная окружения RULE_ROOT, иначе — папка rule рядом
# с этим файлом: так сервер работает после переноса проекта в любой каталог.
RULE_ROOT_DEFAULT = str(Path(__file__).resolve().parent.parent / "rule")

# Что агент видит при подключении (MCP initialize). Первая строка — короткое «что это»,
# дальше — минимум: инструменты и основной сценарий.
_INSTRUCTIONS = (
    "chunk-cutter-ppl-de: нарезка немецких предложений на смысловые блоки для заучивания.\n"
    "segment_german(text) — нарезать текст; health_check() — проверить, что инструмент работает."
)

mcp = FastMCP("chunk-cutter-ppl-de", instructions=_INSTRUCTIONS)
# FastMCP в mcp 1.27 не пробрасывает version в initialize: serverInfo.version показывал
# версию пакета mcp (1.27.2), а не сервера. Ставим версию из version.json.
mcp._mcp_server.version = _get_server_version()

# Описания инструментов — всё, что агент знает об инструменте. Первая фраза — короткая
# (<= 100 символов): клиенты показывают её в каталоге инструментов одной строкой.
# Никаких путей, версий, имён библиотек и проектных внутренностей здесь нет.
_HEALTH_DESC = (
    "Проверяет, что инструмент работает (модель загружена).\n"
    "Без аргументов; первый вызов может занять десятки секунд.\n"
    "Выход: {ok, notes}: ok=false и причина в notes — если что-то не так, иначе notes пуст."
)

_SEGMENT_DESC = (
    "Режет немецкий текст на смысловые блоки — фразы для заучивания.\n"
    "Вход: text — строка (предложения делятся автоматически) или список строк.\n"
    "Выход: {sentences: [{input_index — номер входного текста (с 1), text — предложение "
    "после чистки, blocks — блоки текстом как в исходнике, word_counts — число слов в "
    "каждом блоке}], normalized — правки текста: [{what, count}]}.\n"
    "Слова, порядок слов и пунктуация не меняются."
)


# ВАЖНО (исторический замер 20.11 на VM, пакет читался с сетевой шары): `import stanza`
# на верхнем уровне стоил 63 с, а MCP-клиент ждёт ответа на initialize 8 с.
# Handshake обязан отвечать быстро, поэтому stanza импортируется лениво — при первой
# загрузке пайплайна, а не при старте сервера.
def _stanza():
    """Модуль stanza (ленивый импорт). Аннотации ниже — строковые, чтобы не тянуть импорт."""
    import stanza
    return stanza


_pipeline: "stanza.Pipeline | None" = None
_pipeline_lock = threading.Lock()
_load_notes: list[str] = []


def _load_pipeline() -> "stanza.Pipeline":
    """Пайплайн из локального кэша (без сети): tokenize, MWT, POS, леммы, зависимости.

    Constituency не грузим: правило V4 считает оценку границы по дереву зависимостей."""
    try:
        stanza = _stanza()
        return stanza.Pipeline(
            lang=LANGUAGE,  # в Stanza 1.15 параметр называется lang
            processors=PROCESSORS,
            download_method=None,  # офлайн: только локальный кэш, без сети
            verbose=False,
        )
    except Exception as exc:  # noqa: BLE001
        _log("PIPELINE ERROR: %s" % exc)   # подробности — в лог; агенту — генерик-причина
        _load_notes.append("модель не загружена")
        raise RuntimeError("модель не загружена")


def get_pipeline() -> "stanza.Pipeline":
    """Ленивый singleton: пайплайн грузится один раз при первом вызове инструмента."""
    global _pipeline
    if _pipeline is None:
        with _pipeline_lock:
            if _pipeline is None:
                _pipeline = _load_pipeline()
    return _pipeline


def _texts_arg(text):
    """Нормализация входного text: str | list[str] | JSON-строка списка '["..."]' ->
    список текстов. Один вызов на весь пакет."""
    if isinstance(text, (list, tuple)):
        return [str(t) for t in text]
    if isinstance(text, str):
        s = text.strip()
        if s.startswith("["):
            try:
                arr = json.loads(s)
                if isinstance(arr, list) and arr and all(isinstance(x, str) for x in arr):
                    return arr
            except Exception:  # noqa: BLE001 — обычное предложение со скобкой
                pass
        return [text]
    raise ValueError("text: str | list[str] | JSON-строка списка строк")


def _segment_german_impl(text) -> dict:
    """Нарезка текста на блоки.

    text — строка или список строк (предложения делятся автоматически).
    Перед разбором текст чистится от технического мусора; список правок — в normalized
    в человекочитаемом виде ([{what, count}], без внутренних id). Слова и пунктуация
    исходника сохраняются. В ответе — только нужное агенту: sentences[{input_index,
    text, blocks, word_counts}] и normalized (без путей, версий и статусов).
    Пример: segment_german("Ich habe bei der Firma gearbeitet.") →
    {"sentences": [{"input_index": 1, "text": "Ich habe bei der Firma gearbeitet.",
                    "blocks": ["Ich habe", "bei der Firma gearbeitet."], "word_counts": [2, 4]}],
     "normalized": []}
    """
    seg, cfg, pipe = get_segmenter(), rule_config(), get_pipeline()
    # id правки из normalize.py -> человекочитаемое название (RULES: [(id, what), ...])
    fix_names = dict(getattr(getattr(seg, "N", None), "RULES", []))
    out, all_fixes = [], []
    for k, t in enumerate(_texts_arg(text)):
        sentences, fixes = seg.segments_of_text(t, cfg, pipe)
        for f in fixes:
            fix = {"what": fix_names.get(f.get("rule"), f.get("rule")), "count": f.get("count")}
            if fix not in all_fixes:
                all_fixes.append(fix)
        for x in sentences:
            out.append({
                "input_index": k + 1,
                "text": x["text"],
                "blocks": x["blocks"],
                "word_counts": x["lens"],
            })
    return {"sentences": out, "normalized": all_fixes}


def segment_german(
    text: Annotated[str | list[str], Field(
        description="Немецкий текст: строка (предложения делятся автоматически) или "
                    "список строк.")],
) -> dict:
    return _run_tool("segment_german", lambda: _segment_german_impl(text))


# ============================ правило и нарезчик ==============================
# Нарезчик (rule/segment.py), validator.py, который он импортирует, и rule/config.json —
# артефакты разработки в RULE_ROOT. Сервер — тонкая read-only обёртка: config.json
# перечитывается на КАЖДЫЙ вызов (правка правила действует без рестарта сервера).
_RULE = None
_RULE_NOTE: str | None = None
_SEG = None
_SEG_NOTE: str | None = None


def _rule_root() -> str:
    """Папка правила: env RULE_ROOT, иначе папка по умолчанию."""
    return os.environ.get("RULE_ROOT", RULE_ROOT_DEFAULT)


def _config_path() -> str:
    return os.path.join(_rule_root(), "config.json")


def _load_rule() -> None:
    """Импорт validator.py из RULE_ROOT (его импортирует segment.py). Нет файла — сервер
    не падает: segment_german не регистрируется, причина — в health_check().notes.
    Агенту — генерик-строка без путей; подробности — в server.log."""
    global _RULE, _RULE_NOTE
    root = _rule_root()
    path = os.path.join(root, "validator.py")
    if not os.path.exists(path):
        _RULE_NOTE = "нарезка не подключена (проверьте RULE_ROOT)"
        _log("RULE_STATUS: нет validator.py; RULE_ROOT=%s" % root)
        return
    try:
        ref_dir = os.path.dirname(path)
        if ref_dir not in sys.path:
            sys.path.insert(0, ref_dir)   # segment.py импортирует validator.py рядом
        spec = importlib.util.spec_from_file_location("rule_validator", path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["rule_validator"] = mod
        sys.modules.setdefault("validator", mod)   # segment.py делает import validator
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        _RULE = mod
    except Exception as exc:  # noqa: BLE001
        _RULE_NOTE = "нарезка не подключена (проверьте RULE_ROOT)"
        _log("RULE_STATUS: импорт validator.py: %s; RULE_ROOT=%s" % (exc, root))


def get_rule():
    if _RULE is None:
        raise RuntimeError(_RULE_NOTE or "нарезка не подключена")
    return _RULE


def _load_segmenter() -> None:
    """Импорт segment.py из RULE_ROOT (нарезчик)."""
    global _SEG, _SEG_NOTE
    root = _rule_root()
    path = os.path.join(root, "segment.py")
    if not os.path.exists(path):
        _SEG_NOTE = "нарезка не подключена (проверьте RULE_ROOT)"
        _log("SEGMENTER: нет segment.py; RULE_ROOT=%s" % root)
        return
    try:
        ref_dir = os.path.dirname(path)
        if ref_dir not in sys.path:
            sys.path.insert(0, ref_dir)
        spec = importlib.util.spec_from_file_location("rule_segment", path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["rule_segment"] = mod
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        _SEG = mod
    except Exception as exc:  # noqa: BLE001
        _SEG_NOTE = "нарезка не подключена (проверьте RULE_ROOT)"
        _log("SEGMENTER: импорт segment.py: %s; RULE_ROOT=%s" % (exc, root))


def get_segmenter():
    if _SEG is None:
        raise RuntimeError(_SEG_NOTE or "нарезка не подключена")
    return _SEG


def rule_config():
    """config.json перечитывается каждый раз — свежее правило без рестарта сервера."""
    return get_rule().load_cfg(_config_path())


def _canonical_hash(cfg: dict) -> str:
    """sha256 канонического JSON — только для строки лога (агенту не отдаётся)."""
    clean = {k: v for k, v in cfg.items() if not str(k).startswith("_")}
    blob = json.dumps(clean, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _rule_status_text() -> str:
    """Статус правила для журнала на старте (в ответы агента не попадает)."""
    root = _rule_root()
    if _RULE is not None and os.path.exists(_config_path()):
        try:
            cfg = rule_config()
            return "rule %s, config_hash=%s; RULE_ROOT=%s" % (
                cfg.get("_version"), _canonical_hash(cfg), root)
        except Exception as exc:  # noqa: BLE001
            return "rule error: %s; RULE_ROOT=%s" % (exc, root)
    reason = _RULE_NOTE or "validator.py не подключён"
    return "rule not connected: %s; RULE_ROOT=%s" % (reason, root)


# ============================ статус инструмента =============================
def _health_check_impl() -> dict:
    """Статус для агента: {ok, notes}. Без путей, версий, имён библиотек и метрик.

    Первый вызов поднимает модель (десятки секунд) — заодно это и проверка, что она
    грузится. Если что-то не так (нет модели, правила, нарезчика) — ok=false, причина
    в notes (генерик-строки; подробности — в server.log)."""
    notes = (list(_load_notes) + ([_RULE_NOTE] if _RULE_NOTE else [])
             + ([_SEG_NOTE] if _SEG_NOTE else []))
    try:
        get_pipeline()
    except Exception:  # noqa: BLE001 — статус, а не падение инструмента
        if not _load_notes:
            notes.append("модель не загружена")
    return {"ok": not notes, "notes": notes}


@_async_tool("health_check", _HEALTH_DESC)
def health_check() -> dict:
    return _run_tool("health_check", lambda: _health_check_impl())


def _torch_version() -> str:
    """Версия torch для строки START: без импорта torch (он тянет ~200 МБ и секунды старта)."""
    try:
        from importlib.metadata import version
        return version("torch")
    except Exception:  # noqa: BLE001
        return "n/a"


def _stanza_version() -> str:
    """Версия stanza для строки START — без импорта stanza (на сетевом диске это ~63 с,
    а initialize клиента ждёт секунды). importlib.metadata читает метаданные колеса."""
    try:
        from importlib.metadata import version
        return version("stanza")
    except Exception:  # noqa: BLE001
        return "n/a"


def _warmup() -> None:
    """Импорт тяжёлых зависимостей ДО старта event loop.

    ЗАМЕР 20.11 (воспроизведено на мини-сервере в 40 строк): `import torch` внутри уже
    работающего MCP-сервера (event loop поднят, stdio-пайпы открыты) ВИСНЕТ НАВСЕГДА —
    ни в главном потоке, ни в anyio.to_thread. Причина: torch при первом импорте поднимает
    пул потоков (OpenMP/intra-op) и конфликтует с asyncio-петлёй и stdio-обёртками anyio
    на Windows. Признак в логе — «TOOL health_check start» без «ok».

    Тот же тест, но с импортом до mcp.run(): 0.1 с на вызов, пайплайн 24.5 с — всё отвечает.
    Поэтому нагружаем torch и stanza синхронно на старте (вне петли) и только потом отдаём
    управление stdio-транспорту.
    """
    t0 = time.perf_counter()
    try:
        _stanza()
    except Exception as exc:  # noqa: BLE001
        _log("WARN: import stanza failed at warmup: %s" % exc)
    try:
        import torch  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        _log("WARN: import torch failed at warmup: %s" % exc)
    _log("WARMUP done %.1f ms (torch+stanza импортированы до старта event loop)"
         % ((time.perf_counter() - t0) * 1000))


def main() -> None:
    rule_status = _rule_status_text()
    if rule_status.startswith(("rule not connected", "rule error")):
        _log("RULE_STATUS: причина: %s; фактический RULE_ROOT=%s" % (rule_status, _rule_root()))
    # stanza импортируется лениво (см. _stanza): на старте сервера его ещё нет, а в баннере
    # нужна только версия — берём её из importlib.metadata, без импорта 63-секундного пакета
    _log(
        "START server_version=%s stanza=%s python=%s torch=%s rule=%s log=%s" % (
            _get_server_version(),
            _stanza_version(),
            sys.version.split()[0],
            _torch_version(),
            rule_status,
            _SERVER_LOG_FILE,
        )
    )
    # ВАЖНО: до mcp.run() — иначе первый же import torch внутри инструмента вешает сервер
    _warmup()
    mcp.run()  # stdio transport


# Нарезчик подключаем до регистрации segment_german: нет правила или нарезчика —
# инструмента нет (причина — в health_check().notes), сервер живёт.
_load_rule()
_load_segmenter()
if _RULE is not None and _SEG is not None:
    _async_tool("segment_german", _SEGMENT_DESC)(segment_german)


if __name__ == "__main__":
    main()
