# chunk-cutter-ppl-de — локальный MCP-сервер: нарезка немецкого текста на блоки

MCP-сервер (stdio) для **нарезки немецкого текста на блоки** (смысловые фразы для
заучивания) по правилу V4. Работает полностью офлайн: модели Stanford Stanza 1.15.0 (CPU)
берутся из локального каталога `<PROJECT_ROOT>\.stanza\models` (переопределяется
`STANZA_RESOURCES_DIR`), `download_method=None` — сеть не используется.

Агент в другом проекте видит только сервер (файлов проекта у него нет), поэтому поверхность
минимальная: два инструмента — `segment_german` и `pipeline_info`.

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

Замените `<PROJECT_ROOT>` на каталог, куда склонирован проект (в JSON нужен абсолютный путь —
в конфиге клиента относительные не работают). Готовую запись с абсолютными путями создаёт
установщик: `<PROJECT_ROOT>\mcp-snippet.json`.

## Инструменты

| Инструмент | Назначение |
|---|---|
| `segment_german(text)` | **Нарезка на блоки по правилу V4.** `text` — строка (абзац/страница: предложения делятся сами) или список строк. Ответ: `sentences[]` (`item` — номер входного текста, `text` — предложение после чистки, `blocks` — блоки текстом как в исходнике, `lens` — слов в блоке) и `normalized` — что почищено в тексте |
| `pipeline_info()` | Статус: `{ok, offline, notes}` — работает ли инструмент; `notes` пусто, если всё в порядке |

Пример нарезки (страница целиком):

```json
segment_german("Meine Dienstleistungen umfassen nicht nur die Arbeit an Heizungsanlagen. ...")
→ {"sentences": [{"item": 1, "text": "...", "blocks": ["Meine Dienstleistungen umfassen",
   "nicht nur", "die Arbeit", ...], "lens": [3, 2, 2, ...]}], "normalized": []}
```

## Как устроено

- Нарезчик — `rule/segment.py`; он импортирует `rule/validator.py` и читает числа из
  `rule/config.json`. Путь к папке правила — переменная `RULE_ROOT` (дефолт — папка `rule`
  рядом с сервером: `server.py` вычисляет его от своего расположения).
- Нет нарезчика или правила — `segment_german` не регистрируется, причина в
  `pipeline_info().notes`; сервер при этом жив.
- `config.json` перечитывается на каждый вызов: правка правила действует без перезапуска.
- Валидатор (`rule/validator.py`), регресс (`rule/smoke_test.py`) и разметка агенту не
  показываются — это инструменты разработки (CLI/CI).
- Модели распаковывает `scripts/unpack_models.py` (или установщик).

## Файлы

- `server.py` — сам MCP-сервер (FastMCP, stdio): нарезка (Stanza) + `pipeline_info`
- `version.json` — версия сервера (её видно в `serverInfo.version`)
