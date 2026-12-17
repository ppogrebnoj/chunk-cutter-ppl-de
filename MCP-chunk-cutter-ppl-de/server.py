#!/usr/bin/env python3
"""chunk-cutter-ppl-de MCP server (stdio).

Локальный MCP-сервер для синтаксического анализа немецкого языка на базе
Stanford Stanza 1.15.0 (CPU). Работает полностью офлайн: модели берутся из
контрактного каталога проекта <root>\\.stanza\\models
(переопределяется STANZA_RESOURCES_DIR), download_method=None — сеть не используется
и повторная загрузка не требуется.

Запуск:  python server.py
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
import threading
import time
import datetime
import functools
from pathlib import Path
from typing import Annotated

import anyio
from pydantic import Field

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
    """Обёртка для инструмента: лог start/ok/error + время. Возвращает результат."""
    _log("TOOL %s start" % name)
    t0 = time.perf_counter()
    try:
        res = fn()
    except Exception as exc:  # noqa: BLE001
        _log("TOOL %s ERROR %.1f ms: %s" % (name, (time.perf_counter() - t0) * 1000, str(exc)))
        raise
    ms = (time.perf_counter() - t0) * 1000
    extra = ""
    if isinstance(res, dict):
        # Клиент всегда видит состояние правила и фактический RULE_ROOT — даже когда правило
        # не подключено (иначе «сервер отвечает, но судьи нет» выглядит как поломка сервера).
        st = _rule_status_text()
        res["rule_status"] = st
        extra = " rule_status=%s" % st
        v = res.get("verdict")
        if v is not None:
            extra = " verdict=%s" % v
        elif res.get("gate_passed") is not None:
            extra = " gate=%s" % str(res["gate_passed"])
    _log("TOOL %s ok %.1f ms%s" % (name, ms, extra))
    return res

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

# ---------------------------------------------------------------------------
# ВАЖНО (замер 20.11): синхронный инструмент FastMCP вызывает
# `fn(**args)` ПРЯМО ВНУТРИ asyncio-петли (func_metadata.py: `return fn(...)`), без
# переноса в поток. Долгая синхронная работа блокирует event loop stdio-транспорта:
# сервер не читает stdin и не пишет ответ → клиент получает таймаут, хотя в server.log
# всё «висит на TOOL ... start».
#
# Замер на локальном диске (D:\KI_WORK): pipeline_info 27–40 с, rule_self_test 105–130 с.
# Клиент pi ждёт initialize 8 с, а на вызов инструмента — секунды. Поэтому каждый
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
        # Все инструменты только читают (единственная запись — server.log): агент видит
        # readOnlyHint и не спрашивает подтверждения на каждый вызов.
        return mcp.tool(name=name, description=description,
                        annotations=ToolAnnotations(readOnlyHint=True))(wrapper)
    return deco

LANGUAGE = "de"
PROCESSORS = "tokenize,mwt,pos,lemma,depparse"   # правило работает на зависимостях

# Правило сегментации (validator.py + config.json) живёт отдельно от сервера.
# Путь — переменная окружения RULE_ROOT (поле env в mcp.json), иначе — дефолт:
# папка «правило» рядом с этим файлом (MCP-chunk-cutter-ppl-de/../rule). Так сервер
# работает после переноса проекта в любой каталог, без правки кода.
RULE_ROOT_DEFAULT = str(Path(__file__).resolve().parent.parent / "rule")

# Что агент видит при подключении (MCP initialize). Клиенты показывают instructions
# по-разному (в системный промпт или одной строкой), поэтому первая строка — короткое
# «что это», дальше — рабочий минимум: инструменты, порядок работы, границы.
_INSTRUCTIONS = (
    "chunk-cutter-ppl-de: нарезка немецких предложений на блоки (смысловые фразы для "
    "заучивания) по правилу V4 и проверка готовой разбивки.\n"
    "Инструменты: segment_german — нарезать текст (основной); check_segmentation — судья: "
    "verdict, violations с подсказками, warnings, penalties; parse_german — синтаксис (леммы, "
    "POS, зависимости, MWT); rule_info — паспорт правила (числа, запреты, штрафы, коды, "
    "config_hash); rule_self_test — регресс правила (~30 с); pipeline_info — статус сервера.\n"
    "Порядок: разбить текст → segment_german(text); проверить свою или чужую разбивку → "
    "check_segmentation (один элемент — одно предложение); при verdict=non_compliant исправить "
    "по detail/suggestion и проверить снова до compliant.\n"
    "Офлайн, только немецкий язык. Первый вызов поднимает модель Stanza — может занять десятки "
    "секунд. Актуальные числа правила и коды — rule_info()."
)

mcp = FastMCP("chunk-cutter-ppl-de", instructions=_INSTRUCTIONS)
# FastMCP в mcp 1.27 не пробрасывает version в initialize: serverInfo.version показывал
# версию пакета mcp (1.27.2), а не сервера. Ставим версию из version.json.
mcp._mcp_server.version = _get_server_version()

# ВАЖНО (исторический замер 20.11 на VM, пакет читался с сетевой шары): `import stanza`
# на верхнем уровне стоил 63 с, а MCP-клиент ждёт ответа на initialize 8 с
# (pi-web-ui: mcp-bridge.js, start(timeoutMs = 8000) — не настраивается из mcp.json).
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

    Constituency не грузим: правило V4 считает оценку границы по дереву зависимостей,
    а модель составляющих добавляла ~1.7 с к старту и память."""
    try:
        stanza = _stanza()
        return stanza.Pipeline(
            lang=LANGUAGE,  # в Stanza 1.15 параметр называется lang
            processors=PROCESSORS,
            download_method=None,  # офлайн: только локальный кэш, без сети
            verbose=False,
        )
    except Exception as exc:  # noqa: BLE001
        _load_notes.append(f"Не удалось загрузить '{PROCESSORS}': {exc}")
        raise RuntimeError("Stanza pipeline не удалось загрузить: " + "; ".join(_load_notes))


def get_pipeline() -> "stanza.Pipeline":
    """Ленивый singleton: пайплайн грузится один раз при первом вызове инструмента."""
    global _pipeline
    if _pipeline is None:
        with _pipeline_lock:
            if _pipeline is None:
                _pipeline = _load_pipeline()
    return _pipeline


def _word_dict(d: dict) -> dict:
    """Нормализует запись word из Token.to_dict() (Stanza 1.15)."""
    return {
        "id": d.get("id"),
        "text": d.get("text"),
        "lemma": d.get("lemma"),
        "upos": d.get("upos"),
        "xpos": d.get("xpos"),
        "features": d.get("feats"),
        "head": d.get("head"),
        "dep": d.get("deprel"),
    }


def _sentence_words(doc, s) -> list[dict]:
    """Плоский список слов предложения (с учётом MWT-расширений).

    Каждой записи добавлены is_mwt / mwt_id — ИСТОЧНИК ТОЛЬКО STANZA:
    Token.is_mwt() и Token.id. Без вычисления/гадания из text/lemma/upos.
    Для MWT t.id — диапазон Word-ID (a, b); в JSON — список [a, b].
    Слова одного MWT собираются по mwt_id."""
    words: list[dict] = []
    for t in s.tokens:
        is_mwt = bool(t.is_mwt())
        # МWT — диапазон Word-ID; одиночный токен — свой int id.
        mwid = list(t.id) if len(t.id) > 1 else t.id[0]
        for d in t.to_dict():
            w = _word_dict(d)
            w["is_mwt"] = is_mwt
            w["mwt_id"] = mwid
            words.append(w)
    return words


def _sentence_tokens(doc, s) -> list[dict]:
    """Параллельный список поверхностных токенов: один объект на каждый
    Sentence.token. Содержит MWT-флаг (Token.is_mwt()), явный перечень
    word_ids — Word-ID, входящие в токен, и offsets start_char/end_char.
    Нужен для восстановления поверхностного текста/пунктуации,
    диапазона MWT и вырезания текста блока по позициям символов (SPEC §4)."""
    tokens: list[dict] = []
    for t in s.tokens:
        tokens.append({
            "id": list(t.id) if len(t.id) > 1 else t.id[0],  # int; MWT: [a,b]
            "text": t.text,
            "start_char": t.start_char,  # offset в тексте предложения (SPEC §4)
            "end_char": t.end_char,
            "is_mwt": bool(t.is_mwt()),
            "word_ids": [w.id for w in t.words],
        })
    return tokens


def _texts_arg(text):
    """Нормализация входного текста инструментов анализа: str | list[str] |
    JSON-строка списка '["...","..."]' -> список предложений. Один вызов на
    весь пакет предложений."""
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


def _parse_german_impl(text) -> dict:
    """Синтаксический анализ немецкого текста (Stanza). Возвращает предложения: слова с леммой, UPOS/XPOS, features и зависимостями head/dep; MWT-поля is_mwt (bool) и mwt_id (диапазон Word-ID [a,b] для MWT); parallel list tokens (поверхностные токены с word_ids). Пакет: text = list[str] или JSON-строка списка — все предложения за один вызов; у предложения поле item (номер входного текста, 1-based). Пример: parse_german(["S1.", "S2."])"""
    pipe = get_pipeline()
    sentences = []
    for k, t in enumerate(_texts_arg(text)):
        doc = pipe(t)
        for s in doc.sentences:
            sentences.append({
                "id": len(sentences) + 1,
                "item": k + 1,
                "text": s.text,
                "words": _sentence_words(doc, s),
                "tokens": _sentence_tokens(doc, s),
            })
    return {"language": LANGUAGE, "count": len(sentences), "sentences": sentences}


_PARSE_DESC = (
    "Синтаксический разбор немецкого текста: леммы, POS, зависимости, MWT.\n"
    "Вход: text — строка (одно или несколько предложений) или список строк; "
    "предложения делятся автоматически.\n"
    "Выход: {language, count — предложений, sentences[{id, item, text, words[], tokens[]}]}:\n"
    "- words[]: id (Word-ID, с 1), text, lemma, upos (UPOS-тег), xpos, features (морфология), "
    "head (Word-ID главы; 0 — корень), dep (отношение: nsubj, aux, det, case, root, …), "
    "is_mwt, mwt_id;\n"
    "- tokens[]: поверхностные токены — id (int; у MWT [a, b]), text, start_char, end_char "
    "(смещения в text предложения), is_mwt, word_ids (Word-ID внутри токена);\n"
    "- item — номер входного текста (с 1), id — номер предложения (с 1).\n"
    "MWT — составной токен (im = in + dem): его слова имеют общий mwt_id, резать между ними "
    "нельзя. words[].id — та нумерация Word-ID, которую принимает check_segmentation в toks."
)


@_async_tool("parse_german", _PARSE_DESC)
def parse_german(
    text: Annotated[str | list[str], Field(
        description="Немецкий текст: строка (одно или несколько предложений) или список строк; "
                    "предложения делятся автоматически.")],
) -> dict:
    return _run_tool("parse_german", lambda: _parse_german_impl(text))

_UPDATES_STALE_DAYS = 14


def _updates_info() -> dict:
    """Обновления зависимостей — по ручному снимку, без сети и без оценок.

    installer/deps-snapshot.json пишет разработчик вручную:
    `python installer/install_tools/pins.py --write installer/deps-snapshot.json`.
    Workflow deps-watch только сообщает о новых версиях в issue и ничего не коммитит.
    Файла нет или он битый -> {"available": false}: сервер не падает и ничего не выдумывает.
    """
    try:
        path = Path(_BASE_DIR).parent / "installer" / "deps-snapshot.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        as_of = str(data.get("as_of") or "")
        stale = None
        try:
            when = datetime.datetime.strptime(as_of, "%Y-%m-%dT%H:%M:%SZ")
            now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
            stale = max(0, (now - when).days)
        except ValueError:
            pass
        outdated = [{"name": n, "current": (v or {}).get("current"), "latest": (v or {}).get("latest")}
                    for n, v in (data.get("packages") or {}).items()
                    if (v or {}).get("latest") and v.get("latest") != v.get("current")]
        m = data.get("models") or {}
        return {"available": True, "as_of": as_of,
                "stale": stale is not None and stale >= _UPDATES_STALE_DAYS,
                "stale_days": stale, "stale_after_days": _UPDATES_STALE_DAYS,
                "python": data.get("python"),
                "outdated": sorted(outdated, key=lambda x: x["name"]),
                "models_stanza": m.get("stanza"), "models_ok": m.get("pack_ok")}
    except Exception:  # noqa: BLE001
        return {"available": False}


def _pipeline_info_impl() -> dict:
    """Статус сервера: загруженные процессоры, версии, путь к кэшу, offline-статус."""
    import torch

    pipe = get_pipeline()
    return {
        "server": "chunk-cutter-ppl-de",
        "server_version": _get_server_version(),
        "log_file": _SERVER_LOG_FILE,
        "language": LANGUAGE,
        "processors_loaded": sorted(pipe.processors.keys()),
        "download_method": None,
        "offline": True,
        "model_dir": str(pipe.dir),
        "versions": {
            "python": sys.version.split()[0],
            "stanza": _stanza().__version__,
            "torch": torch.__version__,
        },
        "rule_root": _rule_root(),
        "rule_registered": _RULE is not None,
        "segmenter_registered": _SEG is not None,
        "updates": _updates_info(),
        # notes — почему чего-то нет (правило, нарезчик, пайплайн); пусто — всё подключено
        "notes": (list(_load_notes) + ([_RULE_NOTE] if _RULE_NOTE else [])
                  + ([_SEG_NOTE] if _SEG_NOTE else [])),
    }


# ======================= правило сегментации (судья) =========================
# Единственный код правила - validator.py + config.json (раздел
# "segment"). Сервер - тонкая read-only обёртка: судья (check), регресс
# (self_test), паспорт правила (rule_info). config.json перечитывается на
# КАЖДЫЙ вызов: поправили конфиг - сразу действует, рестарт не нужен.
_RULE = None
_RULE_NOTE: str | None = None


_PIPELINE_DESC = (
    "Статус MCP-сервера: процессоры Stanza, версии, каталог моделей, офлайн, правило.\n"
    "Без аргументов. Первый вызов поднимает пайплайн Stanza (torch, stanza, модели) — это может "
    "занять десятки секунд, это норма, а не таймаут.\n"
    "Выход: {server, server_version, language, processors_loaded, download_method (null — офлайн), "
    "offline, model_dir, versions{python, stanza, torch}, rule_root, rule_registered, "
    "segmenter_registered, updates (снимок доступных обновлений зависимостей), notes (почему "
    "не подключены правило, нарезчик или пайплайн), log_file}."
)


@_async_tool("pipeline_info", _PIPELINE_DESC)
def pipeline_info() -> dict:
    return _run_tool("pipeline_info", lambda: _pipeline_info_impl())


def _rule_root() -> str:
    """Папка правила: env RULE_ROOT, иначе папка по умолчанию."""
    return os.environ.get("RULE_ROOT", RULE_ROOT_DEFAULT)


def _rule_status_text() -> str:
    """Тот же статус, что пишется в журнал на старте; всегда с фактическим путём."""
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


def _config_path() -> str:
    return os.path.join(_rule_root(), "config.json")


def _regression_set() -> str:
    return os.environ.get(
        "RULE_SET",
        os.path.join(os.path.dirname(_rule_root()), "bench", "sets", "corpus52.jsonl"))


def _load_rule() -> None:
    """Импорт validator.py из RULE_ROOT. Нет правила - сервер работает как раньше,
    инструменты судьи просто не регистрируются (не падает)."""
    global _RULE, _RULE_NOTE
    root = _rule_root()
    path = os.path.join(root, "validator.py")
    if not os.path.exists(path):
        _RULE_NOTE = (
            f"правило не подключено: в {root} нет validator.py; проверьте RULE_ROOT")
        _log("RULE_STATUS: %s; RULE_ROOT=%s" % (_RULE_NOTE, root))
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
        _RULE_NOTE = f"правило не подключено: {exc}"
        _log("RULE_STATUS: %s; RULE_ROOT=%s" % (_RULE_NOTE, root))


def get_rule():
    if _RULE is None:
        raise RuntimeError(_RULE_NOTE or "validator.py не подключен")
    return _RULE


_SEG = None
_SEG_NOTE: str | None = None


def _load_segmenter() -> None:
    """Импорт segment.py из RULE_ROOT (нарезчик). Отдельно от судьи: сервер работает,
    даже если нарезчика нет."""
    global _SEG, _SEG_NOTE
    path = os.path.join(_rule_root(), "segment.py")
    if not os.path.exists(path):
        _SEG_NOTE = f"нарезчик не подключён: нет {path}"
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
        _SEG_NOTE = f"нарезчик не подключён: {exc}"


def get_segmenter():
    if _SEG is None:
        raise RuntimeError(_SEG_NOTE or "segment.py не подключен")
    return _SEG


def rule_config():
    """config.json перечитывается каждый раз - свежее правило без рестарта сервера."""
    return get_rule().load_cfg(_config_path())


def _canonical_hash(cfg: dict) -> str:
    """sha256 канонического JSON - доказательство версии суждения."""
    clean = {k: v for k, v in cfg.items() if not str(k).startswith("_")}
    blob = json.dumps(clean, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# ======================= что агент знает о правиле =============================
# Агент видит только MCP-сервер: инструкцию, описания инструментов, схемы аргументов
# и ответы. Всё, что ему нужно для работы, живёт здесь: легенда кодов (общая для
# описания check_segmentation и rule_info().codes), правило словами (rule_info().summary)
# и описания инструментов (строятся из config.json — числа всегда актуальные).
# Коды — из rule/validator.py (check()); паритет стережёт scripts/tests/test_mcp_info.py.
_PENALTY_CODES = {"np_inner": "N1", "before_aux": "AUX", "subj_verb": "SV", "ppmod": "PP"}
_PENALTY_MEANINGS = {
    "N1": "рез внутри именной группы",
    "AUX": "рез перед вспомогательным глаголом",
    "SV": "рез между подлежащим-местоимением и сказуемым",
    "PP": "рез на границе предложного определения",
}


def _code_legend(cfg: dict) -> dict:
    """Легенда кодов ответа судьи: {violations, warnings, penalties} -> {код: смысл}.

    Числа (пределы длины, слоги, веса штрафов) — из cfg: config.json перечитывается
    на каждый вызов, поэтому легенда всегда совпадает с действующим судьёй."""
    min_lex = cfg.get("min_lex", "?")
    cap = cfg.get("cap_lex", "?")
    warn_above = cfg.get("warn_above_lex", "?")
    syl = cfg.get("syllables") or {}
    weights = {_PENALTY_CODES.get(k, k): w for k, w in (cfg.get("penalties") or {}).items()}
    penalties = {}
    for code, meaning in _PENALTY_MEANINGS.items():
        w = weights.get(code)
        penalties[code] = meaning + (f" — вес {w}" if w is not None else "")
    return {
        "violations": {
            "ADP": "рез сразу после предлога (in | seiner Firma) — резать перед предлогом",
            "FUNC": "блок кончается служебным словом (предлог, артикль, союз, частица) — "
                    "сдвинуть рез на слово влево или вправо",
            "PUNCT": "рез перед знаком препинания , . ! ? ; : … — знак к левому блоку",
            "HYPHEN": "рез внутри дефисного слова — держать слово целиком",
            "QUOTE": "рез сразу после открывающей кавычки „ » « ‚ — кавычка к правому блоку",
            "MIN": f"блок из одного слова (минимум {min_lex}) — присоединить к соседнему",
            "MAX": f"блок длиннее {cap} слов — разрезать",
            "P1": "последний блок — только знак препинания — знак к предыдущему блоку",
            "invalid_sentence": "неверный элемент items: пустое sentence, нет blocks/toks, "
                                "блоки не складываются в предложение или блок не найден",
        },
        "warnings": {
            "MIN": "однословный блок допустимого вида: финитный глагол в конце, сокращение, "
                   "вставка в скобках, пункт перечисления",
            "MAX": f"блок из {warn_above} слов (предел {cap}) — допустимо",
            "SYL": f"в блоке больше {syl.get('max_words', '?')} слов есть слово из "
                   f"{syl.get('from', '?')}+ слогов",
            "ADP": "рез внутри предложной группы — допустимо, но слабое место",
            "NORM": "в тексте технический мусор; нарезчик чистит его сам, судья текст не меняет",
        },
        "penalties": penalties,
    }


def _codes_text(cfg: dict) -> str:
    """Легенда кодов строкой — для описания check_segmentation (тот же источник, что rule_info().codes)."""
    leg = _code_legend(cfg)
    return "\n".join((
        "Коды violations (жёсткие ошибки → verdict non_compliant): "
        + "; ".join(f"{k} — {v}" for k, v in leg["violations"].items()) + ".",
        "Коды warnings (допустимо, помечено): "
        + "; ".join(f"{k} — {v}" for k, v in leg["warnings"].items()) + ".",
        "Коды penalties (мягкие штрафы, растят cost): "
        + "; ".join(f"{k} — {v}" for k, v in leg["penalties"].items()) + ".",
    ))


def _rule_summary(cfg: dict) -> str:
    """Правило V4 связным текстом; все числа — из cfg (config.json)."""
    syl = cfg.get("syllables") or {}
    ow = cfg.get("one_word") or {}
    bans = cfg.get("bans") or {}
    pen = cfg.get("penalties") or {}
    min_lex, ideal, cap, warn_above = (cfg.get("min_lex"), cfg.get("ideal_lex"),
                                       cfg.get("cap_lex"), cfg.get("warn_above_lex"))
    parts = [
        f"Блок — смысловая фраза для произнесения на одном дыхании: {min_lex}–{cap} слов, "
        f"норма {ideal:g}; {warn_above} слов — предупреждение MAX, больше — ошибка MAX. "
        "Слово — токен, кроме знаков препинания; числа считаются."
    ]
    if syl:
        parts.append(f"Если в блоке больше {syl.get('max_words')} слов и в нём есть слово из "
                     f"{syl.get('from')}+ слогов — предупреждение SYL.")
    exc = []
    if ow.get("allow_final_verb"):
        exc.append("финитный глагол в конце предложения")
    if ow.get("allow_abbrev"):
        # в config.json сокращения лежат с точкой и без (etc. / etc) — в текст берём по одному
        seen, abbrev = set(), []
        for a in ow["allow_abbrev"]:
            stem = str(a).rstrip(".")
            if stem.lower() not in seen:
                seen.add(stem.lower())
                abbrev.append(stem + ".")
        exc.append("сокращения " + ", ".join(abbrev))
    if ow.get("allow_parenthetical"):
        exc.append("вставка в скобках")
    if ow.get("allow_list_item"):
        exc.append("пункт перечисления (одно слово в цепочке через запятую)")
    parts.append("Блок из одного слова — ошибка MIN"
                 + (", кроме: " + "; ".join(exc) if exc else "") + ".")
    cuts = []
    if bans.get("after_upos"):
        cuts.append("после служебного слова (" + ", ".join(bans["after_upos"]) + ") — FUNC")
    if bans.get("before_punct"):
        cuts.append("перед знаком " + " ".join(bans["before_punct"]) + " — PUNCT")
    if bans.get("inside_hyphen"):
        cuts.append("внутри дефисного слова — HYPHEN")
    if bans.get("after_open_quote") and bans.get("open_quotes"):
        cuts.append("сразу после открывающей кавычки " + " ".join(bans["open_quotes"]) + " — QUOTE")
    cuts.append("сразу после предлога — ADP; последний блок из одного знака — P1")
    parts.append("Нельзя резать: " + "; ".join(cuts) + ".")
    if pen:
        items = []
        for key, w in pen.items():
            code = _PENALTY_CODES.get(key, key)
            items.append(f"{code} — {_PENALTY_MEANINGS.get(code, key)} (вес {w})")
        parts.append("Мягкие штрафы (не запрет, растят cost): " + "; ".join(items) + ".")
    parts.append("verdict: compliant — violations пуст; non_compliant — есть violations; "
                 "invalid_input — неверный ввод. Warnings и penalties вердикт не меняют, "
                 "cost — сумма весов штрафов (меньше — лучше).")
    return " ".join(parts)


def _segment_version() -> str | None:
    """segment_version из config.json (V4) — как measured в rule_info, читается из файла."""
    try:
        raw = json.load(open(_config_path(), encoding="utf-8"))
        return raw.get("segment_version")
    except Exception:  # noqa: BLE001
        return None


def _regression_total() -> str:
    """Сколько предложений в регресс-наборе (для описания rule_self_test); '?' если файла нет."""
    try:
        path = _regression_set()
        with open(path, encoding="utf-8") as f:
            return str(sum(1 for line in f if line.strip() and json.loads(line).get("blocks")))
    except Exception:  # noqa: BLE001
        return "?"


def _tool_descriptions(cfg: dict) -> dict[str, str]:
    """Описания инструментов, которые видит агент (первая строка — короткая, <= 100 символов,
    без точек внутри: клиент показывает её в каталоге инструментов одной строкой).
    Числа правила — из cfg, смысл кодов — из _code_legend."""
    segv = _segment_version() or "V4"
    return {
        "segment_german": (
            f"Нарезает немецкий текст на блоки по правилу {segv} — смысловые фразы для заучивания.\n"
            "Основной инструмент для просьбы «разбей текст на блоки»: режет по правилу сам.\n"
            "Вход: text — немецкий текст строкой (абзац или страница: предложения делятся "
            "автоматически) или списком строк; with_check=true — дополнительно прогнать каждое "
            "предложение через судью (verdict, cost, violations, warnings, penalties).\n"
            "Выход: {language, count — предложений, blocks_total, rule_version, config_hash, "
            "normalized, sentences[]}.\n"
            "sentences[]: id — номер предложения (с 1); item — номер входного текста (с 1); "
            "text — предложение после чистки; blocks — блоки текстом как в исходнике; "
            "block_count; lens — число слов (без пунктуации) в каждом блоке.\n"
            "normalized — что почищено в тексте: [{\"rule\": ..., \"count\": n}] (неразрывные "
            "пробелы, мягкий перенос, лигатуры, прямые кавычки → „…“, переводы строк); слова, "
            "порядок слов и пунктуация не меняются.\n"
            "При with_check=true у предложения ещё verdict, cost и, если есть, violations, "
            "warnings, penalties — поля и коды те же, что у check_segmentation.\n"
            "Проверить свою или чужую разбивку — check_segmentation; числа правила, запреты и "
            "коды — rule_info().\n"
            "Пример: segment_german(\"Ich habe bei der Firma gearbeitet.\") → "
            "sentences[0].blocks = [\"Ich habe\", \"bei der Firma gearbeitet.\"], lens = [2, 4]."
        ),
        "check_segmentation": (
            f"Судья правила {segv}: проверяет готовую разбивку на блоки и объясняет нарушения.\n"
            "Судит только предложенную разбивку (перебора вариантов нет) и не делит текст на "
            "предложения: один элемент items — ровно одно предложение.\n"
            "Вход items: объект, список объектов или JSON-строка:\n"
            "  {\"sentence\": \"Ich weiß es, weil er müde ist.\", "
            "\"blocks\": [\"Ich weiß es,\", \"weil er müde ist.\"]}\n"
            "  {\"sentence\": \"...\", \"toks\": [[1, 3], [4, 8]]}\n"
            "sentence — одно предложение; blocks — блоки текстом по порядку (границы считаются "
            "по длинам блоков, поэтому blocks должны быть кусками sentence); toks — альтернатива "
            "blocks: пары [первый, последний] Word-ID (нумерация как words[].id в parse_german, "
            "включительно) — надёжнее текста. Внутри MWT (im = in + dem) резать нельзя.\n"
            "Выход: {count, all_compliant — true, только если все verdict=compliant, rule_version, "
            "config_hash, results[]}.\n"
            "results[]: {sentence, verdict, violations[], warnings[], penalties[], cost, blocks — "
            "число блоков, lens — слова в блоках, rule_version, config_hash}.\n"
            "verdict: compliant — нарушений нет; non_compliant — есть violations; invalid_input — "
            "неверный элемент (есть verdict, sentence и violations с причиной; остальные поля "
            "могут отсутствовать).\n"
            "violations[] — жёсткие ошибки {type, detail, at, suggestion}; warnings[] — допустимо, "
            "но помечено {type, detail, at, suggestion}; penalties[] — мягкие штрафы {type, detail, "
            "at, weight}; cost — сумма весов штрафов (0 — чисто; на вердикт не влияет).\n"
            "at — позиция: у MIN/MAX/SYL/P1 — номер блока (с 1); у разрезов (ADP/FUNC/PUNCT/"
            "HYPHEN/QUOTE) и штрафов — индекс токена-границы (0-based: столько токенов до "
            "разреза). Точнее ориентируйтесь на пару «лево | право» в detail.\n"
            + _codes_text(cfg) + "\n"
            "Если verdict=non_compliant: исправить по detail/suggestion и вызвать снова до "
            "compliant (или взять эталон — segment_german). Актуальные числа правила — "
            "rule_info(); config_hash — версия правила, которой судили."
        ),
        "rule_info": (
            f"Паспорт правила {segv}: актуальные числа, запреты, штрафы и коды нарушений.\n"
            "Без аргументов. Когда нужно объяснить правило, узнать актуальные числа или "
            "проверить, какой версией правила судят.\n"
            "Выход: {rule_version (версия конфига), segment_version (версия правила), config_hash "
            "(sha256 конфига — доказывает версию суждения), algorithm, "
            "params{min_lex, ideal_lex, cap_lex, warn_above_lex, "
            "w_len, objective}, bans, one_word (исключения для блока из одного слова), syllables, "
            "penalties (веса штрафов), measured (замеры F1), summary (правило связным текстом), "
            "codes (легенда кодов ответа судьи), regression_set, segmenter_ready, rule_root, "
            "registered, rule_status}.\n"
            "Числа читаются из действующей конфигурации правила на каждый вызов — правка "
            "правила действует сразу, без перезапуска сервера.\n"
            "Например: rule_info().summary — правило словами; rule_info().codes — что значит "
            "каждый код в ответе check_segmentation."
        ),
        "rule_self_test": (
            "Регресс правила: эталонная разметка должна пройти валидатор целиком.\n"
            f"Без аргументов, ~30 с (парсит набор из {_regression_total()} предложений). Выход: "
            "{total, compliant, non_compliant, gate_passed, failed_ids, error_codes, "
            "regression_set, rule_version, config_hash}. Это проверка здоровья сервера и "
            "правила, а не рабочий инструмент нарезки."
        ),
    }


def _judge_fields(rep: dict) -> dict:
    """Ответ валидатора -> поля для агента (одинаковые у check_segmentation и
    segment_german with_check): violations / warnings / penalties с едиными ключами."""
    errors = rep.get("errors") or []
    if rep.get("verdict") == "invalid_input" and not errors:
        # validator отдаёт причину отдельным полем reason — агенту нужна она, а не пустой список
        reason = rep.get("reason") or "блоки не складываются в предложение"
        suggestion = ("один элемент items — ровно одно предложение; разделите текст"
                      if "одно предложение" in reason else
                      "blocks: границы идут по длинам блоков; надёжнее toks — пары Word-ID "
                      "из parse_german")
        errors = [{"code": "invalid_sentence", "message": reason,
                   "at": None, "suggestion": suggestion}]
    return {
        "violations": [{"type": e["code"], "detail": e["message"], "at": e.get("at"),
                        "suggestion": e.get("suggestion")} for e in errors],
        "warnings": [{"type": w["code"], "detail": w["message"], "at": w.get("at"),
                      "suggestion": w.get("suggestion")} for w in (rep.get("warnings") or [])],
        "penalties": [{"type": i["code"], "detail": i["message"], "at": i.get("at"),
                       "weight": i.get("weight")} for i in (rep.get("info") or [])],
    }


def _invalid_input(sentence: str, detail: str) -> dict:
    """Ответ судьи на неверный элемент items — одна форма ключей на все случаи."""
    return {"verdict": "invalid_input", "sentence": sentence,
            "violations": [{"type": "invalid_sentence", "detail": detail,
                            "at": None, "suggestion": None}]}


def _parse_payload(sentence: str) -> dict:
    """Разбор одного предложения в формате parse_german (тот же, что видит LLM)."""
    pipe = get_pipeline()
    doc = pipe(sentence)
    if len(doc.sentences) != 1:
        raise ValueError(
            f"ожидается ровно одно предложение, Stanza дала {len(doc.sentences)}")
    s = doc.sentences[0]
    return {"language": "de", "sentences": [{
        "id": 1, "text": s.text,
        "words": _sentence_words(doc, s), "tokens": _sentence_tokens(doc, s),
    }]}


def _blocks_from_toks(sentence: str, toks: list) -> list[str]:
    """toks=[[a,b],...] (Word-ID, b включительно) -> тексты блоков по смещениям
    символов. Номера слов надёжнее текста блока: защита от опечаток в блоке."""
    tokens = _parse_payload(sentence)["sentences"][0]["tokens"]
    out = []
    for a, b in toks:
        a, b = int(a), int(b)
        start = end = None
        for t in tokens:
            ids = t.get("word_ids") or []
            if not ids:
                continue
            if ids[0] == a:
                start = t["start_char"]
            if ids[-1] == b:
                end = t["end_char"]
        if start is None or end is None:
            raise ValueError(f"блок [{a},{b}] не найден в разборе")
        out.append(sentence[start:end].strip())
    # P2: непарный знак препинания в начале блока уходит в конец предыдущего
    for k in range(1, len(out)):
        m = re.match(r"^([,.;:!?]+)\s*(.*)$", out[k])
        if m and m.group(2):
            out[k - 1] = out[k - 1] + m.group(1)
            out[k] = m.group(2)
    return out


def _check_one(item: dict) -> dict:
    cfg = rule_config()
    sentence = (item.get("sentence") or "").strip()
    if not sentence:
        return _invalid_input(sentence, "empty 'sentence'")
    blocks = item.get("blocks")
    if not blocks and item.get("toks"):
        try:
            blocks = _blocks_from_toks(sentence, item["toks"])
        except Exception as exc:  # noqa: BLE001
            return _invalid_input(sentence, str(exc))
    if not blocks:
        return _invalid_input(sentence, "нужны 'blocks' (текст) или 'toks' (Word-ID)")
    rep = get_rule().check(sentence, list(blocks), cfg, pipeline=get_pipeline())
    return {
        "sentence": sentence,
        "verdict": rep["verdict"],
        **_judge_fields(rep),
        "cost": rep.get("cost"),
        "blocks": len(blocks),
        "lens": rep.get("lens"),
        "rule_version": cfg.get("_version"),
        "config_hash": _canonical_hash(cfg),
    }


def _check_segmentation_impl(items) -> dict:
    """Судья правила V4: проверяет СООТВЕТСТВИЕ разбивки человека правилу.

    items - одно или список: {"sentence": "...", "blocks": ["блок1", "блок2"]}
    (текст блоков) ИЛИ {"sentence": "...", "toks": [[1,3],[4,9]]} (Word-ID).
    verdict: compliant | non_compliant | invalid_input.
    violations - ошибки (правило нарушено), warnings - допустимо, но помечено,
    penalties - мягкие штрафы с весом (нарезчик их избегает).
    Пример: check_segmentation({"sentence":"Ich weiß es, weil er müde ist.",
    "blocks":["Ich weiß es,","weil er müde ist."]})"""
    get_rule()
    if isinstance(items, str):
        st = items.strip()
        if st.startswith("{") or st.startswith("["):
            items = json.loads(st)  # JSON-строка пакета/объекта - принимаем как данные
    lst = [items] if isinstance(items, (dict, str)) else list(items)
    lst = [i if isinstance(i, dict) else {"sentence": i} for i in lst]
    results = [_check_one(i) for i in lst]
    cfg = rule_config()
    return {
        "count": len(results),
        "all_compliant": all(r["verdict"] == "compliant" for r in results),
        "rule_version": cfg.get("_version"),
        "config_hash": _canonical_hash(cfg),
        "results": results,
    }


def check_segmentation(
    items: Annotated[dict | list[dict] | str, Field(
        description='Одно предложение или список: {"sentence": "...", "blocks": ["...", "..."]} '
                    'или {"sentence": "...", "toks": [[1, 3], [4, 8]]} (пары Word-ID с 1, '
                    'включительно; надёжнее текста блоков). Можно JSON-строку. '
                    'Один элемент — ровно одно предложение.')],
) -> dict:
    return _run_tool("check_segmentation", lambda: _check_segmentation_impl(items))


def _segment_german_impl(text, with_check: bool = False) -> dict:
    """Нарезка текста на блоки по правилу V4.

    text — строка или список строк (абзац/страница: делится на предложения сам).
    with_check=true — дополнительно прогнать валидатор по своей же нарезке
    (показывает цену штрафов и предупреждения).
    Перед разбором текст чистится от технического мусора (NBSP, мягкие переносы,
    лигатуры, прямые кавычки) — список правок в поле "normalized". Слова и пунктуация
    исходника сохраняются.
    Пример: segment_german("Ich habe bei der Firma gearbeitet.")"""
    seg, val = get_segmenter(), get_rule()
    cfg = rule_config()
    pipe = get_pipeline()
    out, all_fixes = [], []
    for k, t in enumerate(_texts_arg(text)):
        sentences, fixes = seg.segments_of_text(t, cfg, pipe)
        for f in fixes:
            if f not in all_fixes:
                all_fixes.append(f)
        for x in sentences:
            row = {
                "id": len(out) + 1,
                "item": k + 1,
                "text": x["text"],
                "blocks": x["blocks"],
                "block_count": len(x["blocks"]),
                "lens": x["lens"],
            }
            if with_check:
                rep = val.check(x["text"], x["blocks"], cfg, pipeline=pipe)
                row["verdict"] = rep["verdict"]
                row["cost"] = rep.get("cost")
                # те же имена и состав полей, что у check_segmentation
                for key, items in _judge_fields(rep).items():
                    if items:
                        row[key] = items
            out.append(row)
    return {
        "language": LANGUAGE,
        "count": len(out),
        "blocks_total": sum(r["block_count"] for r in out),
        "rule_version": cfg.get("_version"),
        "config_hash": _canonical_hash(cfg),
        "normalized": all_fixes,
        "sentences": out,
    }


def segment_german(
    text: Annotated[str | list[str], Field(
        description="Немецкий текст: строка (абзац или страница — предложения делятся "
                    "автоматически) или список строк.")],
    with_check: Annotated[bool, Field(
        description="true — дополнительно проверить нарезку судьёй: verdict, cost и, если есть, "
                    "violations, warnings, penalties у каждого предложения.")] = False,
) -> dict:
    return _run_tool("segment_german", lambda: _segment_german_impl(text, with_check))


def _rule_self_test_impl() -> dict:
    """Регресс: разметка bench/sets/corpus52.jsonl должна проходить валидатор
    целиком (гейт G4). Медленно (~30 с): парсит 52 предложения.

    Пример: rule_self_test() -> {"total":52,"compliant":52,"gate_passed":true}"""
    cfg = rule_config()
    path = _regression_set()
    if not os.path.exists(path):
        return {"error": f"нет набора: {path}", "gate_passed": False}
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    failed, codes = [], {}
    for r in rows:
        if not r.get("blocks"):
            continue
        rep = get_rule().check(r["sentence"], r["blocks"], cfg, pipeline=get_pipeline())
        if rep["verdict"] != "compliant":
            failed.append(r["id"])
            for e in rep["errors"]:
                codes[e["code"]] = codes.get(e["code"], 0) + 1
    total = len([r for r in rows if r.get("blocks")])
    return {
        "total": total,
        "compliant": total - len(failed),
        "non_compliant": len(failed),
        "gate_passed": total > 0 and not failed,
        "failed_ids": failed,
        "error_codes": codes,
        "regression_set": path,
        "rule_version": cfg.get("_version"),
        "config_hash": _canonical_hash(cfg),
    }


def rule_self_test() -> dict:
    return _run_tool("rule_self_test", lambda: _rule_self_test_impl())


def _rule_info_impl() -> dict:
    """Паспорт правила: версия, hash конфига, параметры нарезки, запреты, штрафы,
    измеренные цифры, путь регресс-набора, summary (правило словами) и codes (легенда
    кодов ответа судьи) — то, что агент видит вместо RULE.md.

    Пример: rule_info()"""
    cfg = rule_config()
    measured = {}
    try:
        raw = json.load(open(_config_path(), encoding="utf-8"))
        measured = raw.get("segment", {}).get("measured", {})
    except Exception:  # noqa: BLE001
        pass
    return {
        "rule_root": _rule_root(),
        "registered": True,
        "rule_version": cfg.get("_version"),
        "segment_version": _segment_version(),
        "config_hash": _canonical_hash(cfg),
        "algorithm": cfg.get("algorithm"),
        "params": {k: cfg.get(k) for k in
                   ("min_lex", "ideal_lex", "cap_lex", "warn_above_lex", "w_len", "objective")},
        "bans": cfg.get("bans"),
        "one_word": cfg.get("one_word"),
        "penalties": cfg.get("penalties"),
        "syllables": cfg.get("syllables"),
        "measured": measured,
        # summary и codes — то, что нужно агенту, чтобы объяснить правило и разобрать ответ судьи
        "summary": _rule_summary(cfg),
        "codes": _code_legend(cfg),
        "regression_set": _regression_set(),
        "segmenter_ready": _SEG is not None,
    }


def rule_info() -> dict:
    return _run_tool("rule_info", lambda: _rule_info_impl())


def _torch_version() -> str:
    """Версия torch для строки START: без импорта torch (он тянет ~200 МБ и секунды старта).
    importlib.metadata читает метаданные колеса; настоящий torch.__version__ виден в pipeline_info."""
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
    на Windows. Признак в логе — «TOOL pipeline_info start» без «ok».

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


# Правило подключаем до регистрации инструментов: нет правила — судьи нет,
# сервер живёт как раньше.
_load_rule()
_load_segmenter()
if _RULE is not None:
    # описания строятся из config.json: числа и коды в них всегда совпадают с действующим правилом
    _DESCRIPTIONS = _tool_descriptions(rule_config())
    if _SEG is not None:
        _async_tool("segment_german", _DESCRIPTIONS["segment_german"])(segment_german)
    _async_tool("check_segmentation", _DESCRIPTIONS["check_segmentation"])(check_segmentation)
    _async_tool("rule_self_test", _DESCRIPTIONS["rule_self_test"])(rule_self_test)
    _async_tool("rule_info", _DESCRIPTIONS["rule_info"])(rule_info)


if __name__ == "__main__":
    main()
