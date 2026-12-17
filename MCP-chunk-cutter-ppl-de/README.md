# chunk-cutter-ppl-de — локальный MCP-сервер: разбор, нарезка на блоки, судья правила

Документация по библиотеке https://github.com/stanfordnlp/stanza

MCP-сервер (stdio) для **синтаксического анализа немецкого языка** на базе
[Stanford Stanza](https://stanfordnlp.github.io/stanza/index.html) 1.15.0 (CPU).
Работает **полностью офлайн**: модели берутся из локального кэша, сеть не
используется и повторная загрузка ресурсов не требуется.

## Окружение (эталон)

Актуальные версии зафиксированы в `installer/requirements.lock`.

| Пакет   | Версия       |
|---------|--------------|
| Python  | 3.15         |
| stanza  | 1.15.0       |
| torch   | 2.15.0+cpu   |
| numpy   | 2.5.5        |
| mcp     | 1.27.2       |

Каталог моделей по контракту:
`<PROJECT_ROOT>\.stanza\models`

Переопределяется переменной `STANZA_RESOURCES_DIR` — ею же пользуется
`scripts/unpack_models.py`, если модели распакованы не в стандартный каталог.

По контракту — 5 процессоров (`tokenize,mwt,pos,lemma,depparse`), ≈315 МБ.
Исходный архив `default.zip` (~809 МБ) в каталог моделей не распаковывается.

Сервер создаёт пайплайны с `download_method=None` — Stanza не обращается к сети
и читает модели только оттуда (это и есть контрактный каталог проекта).

## Запуск

```bat
REM из корня проекта (путь к проекту любой)
python MCP-chunk-cutter-ppl-de\server.py
```

## Подключение к MCP-клиенту

Универсальный конфиг (stdio):

```json
{
  "mcpServers": {
    "chunk-cutter-ppl-de": {
      "command": "<PROJECT_ROOT>\\.venv\\Scripts\\python.exe",
      "args": ["<PROJECT_ROOT>\\MCP-chunk-cutter-ppl-de\\server.py"],
      "env": {
        "RULE_ROOT": "<PROJECT_ROOT>\\rule",
        "PYTHONUTF8": "1",
        "STANZA_RESOURCES_DIR": "<PROJECT_ROOT>\\.stanza\\models"
      }
    }
  }
}
```

Замените `<PROJECT_ROOT>` на каталог, куда склонирован проект (в JSON нужен
абсолютный путь — в конфиге клиента относительные не работают).

## Инструменты

| Инструмент                     | Назначение                                                                 |
|--------------------------------|----------------------------------------------------------------------------|
| `segment_german(text, with_check=false)` | **Нарезка на блоки по правилу V4.** `text` — строка или список (абзац/страница делятся на предложения сами). Возвращает `sentences[].blocks` (текстом, как в исходнике), `lens` (слов в блоке), `blocks_total`, `normalized` (чистка мусора); при `with_check=true` — ещё `verdict`, `cost` и, если есть, `violations`, `warnings`, `penalties` (те же поля и коды, что у судьи) |
| `parse_german(text)`           | Токены с леммой, UPOS/XPOS, морфологией (`features`) и зависимостями (`head`/`dep`) по предложениям. Плюс MWT-поля (`is_mwt`, `mwt_id`), параллельный список `tokens` и offsets `start_char`/`end_char` |
| `pipeline_info()`              | Статус: загруженные процессоры, версии, путь к кэшу моделей, `rule_root`, `rule_registered`, `segmenter_registered`, `notes` (почему что-то не подключено) |
| `check_segmentation(items)` | **Судья правила V4.** Проверка соответствия вашей разбивки правилу: `items` — объект/список/JSON-строка, элемент — `{"sentence", "blocks"}` или `{"sentence", "toks"}`. `verdict: compliant \| non_compliant \| invalid_input`, `violations` (код + где + как поправить), `warnings` (допустимо, но помечено, с `suggestion`), `penalties` (мягкие штрафы с `weight`), `cost`. Пакетный. Судит по **тому же** разбору, что отдаёт `parse_german`; один элемент — ровно одно предложение (иначе `invalid_input`) |
| `rule_self_test()`             | Регресс: ваша разметка `bench/sets/corpus52.jsonl` должна проходить валидатор целиком (`gate_passed`, `failed_ids`, `error_codes`). ~30 с |
| `rule_info()`                  | Паспорт правила: версия, `config_hash`, параметры нарезки, запреты, штрафы, измеренные цифры, путь регресс-набора, `summary` (правило словами) и `codes` (легенда кодов судьи) |

Пример запроса LLM: «Разбери синтаксис предложения *Der schneller Braunhund
jagt die kleine Katze im Garten*» → клиент вызывает `parse_german` и получает JSON с
леммами, POS-тегами и зависимостями каждого токена.

## Что видит агент

Агент работает только с MCP-сервером (исходники проекта ему не передаются), поэтому всё
необходимое для работы сервер отдаёт сам:

- **инструкция сервера** (`initialize.instructions`) — что это, инструменты, порядок работы;
- **описание каждого инструмента** — что делает, вход, выход, коды и что делать при
  `non_compliant`; первая строка описания короткая (до 100 символов), её клиент (Pi)
  показывает в каталоге инструментов одной строкой;
- **схема аргументов** — с описанием каждого параметра;
- **ответы**: `rule_info()` возвращает `summary` (правило словами, числа из `config.json`)
  и `codes` (легенда кодов нарушений, предупреждений и штрафов); `check_segmentation` —
  `violations`/`warnings` с `suggestion` и `penalties` с весом; `rule_version` и
  `config_hash` в ответе нарезчика и судьи — какой версией правила судили.

Списки инструментов и описаний, которые реально отдаёт сервер, печатает живой прогон
`python installer\lib\checks\mcp_probe.py` (по stdio, без MCP-клиента).

## MWT в `parse_german`

**MWT (multi-word tokens)** — поверхностные токены Stanza, расширяющиеся
несколько синтаксических слов (например `im` → `in dem`). Поля:

- **`words[].is_mwt`** — bool: часть ли это MWT. Источником значения
  является только `Token.is_mwt()` в Stanza (не вычисляется из text/lemma).
- **`words[].mwt_id`** — идентификатор поверхностного токена: для MWT —
  диапазон Word-ID `[a, b]`, для одиночного — свой int id. Слова одного MWT
  собираются по единому ключу `mwt_id` (внутри MWT резать нельзя).
- **`tokens[]`** — параллельный список: один объект на каждый поверхностный
  токен (`id`, `text`, `is_mwt`, `word_ids`). Нужен для восстановления
  поверхностного текста/пунктуации и диапазона MWT.

## Судья правила: `RULE_ROOT`

Инструменты судьи (`check_segmentation`, `rule_self_test`, `rule_info`) работают поверх
отдельного проекта правила — `rule` (`validator.py`, `config.json`). Путь задаётся переменной `RULE_ROOT`
(дефолт — папка `rule` рядом с сервером, то есть `<PROJECT_ROOT>\rule`:
`server.py` вычисляет его от своего расположения, абсолютный путь в коде не зашит).

Минимальная строка сниппета: `"env": { "RULE_ROOT": "<PROJECT_ROOT>\\rule", "PYTHONUTF8": "1" }`.

**Правила нет — сервер работает как раньше:**
инструменты судьи просто не регистрируются, причина — в `pipeline_info().notes`.

`config.json` перечитывается на **каждый** вызов: цикл «дельта → перепроверка» работает без
перезапуска сервера, а в ответе лежит `config_hash` — им доказано, какой версией правила
судили.

```json
{
  "mcpServers": {
    "chunk-cutter-ppl-de": {
      "command": "python",
      "args": ["<PROJECT_ROOT>\\MCP-chunk-cutter-ppl-de\\server.py"],
      "env": { "RULE_ROOT": "<PROJECT_ROOT>\\rule", "PYTHONUTF8": "1" }
    }
  }
}
```

Пример нарезки (страница целиком):

```json
segment_german("Meine Dienstleistungen umfassen nicht nur die Arbeit an Heizungsanlagen. ...")
→ {"count": 3, "blocks_total": 14, "sentences": [{"blocks": ["Meine Dienstleistungen umfassen",
   "nicht nur", "die Arbeit", ...], "lens": [3, 2, 2, ...]}, ...]}
```

Пример проверки:

```json
check_segmentation({"sentence": "Ich weiß es, weil er müde ist.",
                    "blocks": ["Ich weiß es,", "weil er müde ist."]})
```

Канонический ввод — номера слов (надёжнее текста блока, защита от опечаток):
`{"sentence": "...", "toks": [[1,4],[5,9]]}`.

Перебора вариантов нет: судья проверяет **только вашу** разбивку, поэтому отвечает
быстро и без ограничений на длину предложения.

## Файлы проекта

- `server.py` — сам MCP-сервер (FastMCP, stdio): анализ (Stanza) + судья правила (обёртка над `rule/validator.py`)