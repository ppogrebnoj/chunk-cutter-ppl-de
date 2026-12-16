# chunk-cutter-ppl-de — нарезка немецкого текста на блоки для заучивания

Предложение режется на смысловые фразы по 2–6 слов. **ppl = Pause Point Locator**
(поиск точек паузы). В руках — **правило** (`RULE.md`), нарезчик, валидатор и
MCP-сервер; все они используют одни и те же числа из `rule/config.json`.

## Быстрый старт (Windows x64)

Нужны только **Windows x64** и **Windows PowerShell 5.1** (`powershell`, не `pwsh`;
PowerShell 7.7 — опционально).

### 1. Скачать и проверить — установка не запускается

Скопируйте строку целиком, вставьте в PowerShell и нажмите Enter: она только скачивает
файлы и сверяет хеш, ничего не устанавливает. Строка одна намеренно: консоль Windows
PowerShell 5.1 вставляет многострочные блоки в обратном порядке строк (issue #91).

```powershell
$b = "https://github.com/ppogrebnoj/chunk-cutter-ppl-de/releases/latest/download"; curl.exe -fsSL --retry 4 --retry-all-errors -o bootstrap.ps1 "$b/bootstrap.ps1"; curl.exe -fsSL --retry 4 --retry-all-errors -o bootstrap.ps1.sha256 "$b/bootstrap.ps1.sha256"; if ($LASTEXITCODE) { throw 'download failed' }; if ((Get-FileHash .\bootstrap.ps1 -Algorithm SHA256).Hash.ToLowerInvariant() -ne ((Get-Content .\bootstrap.ps1.sha256 -Raw).Trim() -split '\s+')[0].ToLowerInvariant()) { throw 'SHA256 mismatch' } else { 'SHA256 OK - можно запускать' }
```

### 2. Запустить

Вставьте **одну** строку, при желании поправьте путь и нажмите Enter. До нажатия
установка не начинается, поэтому путь можно редактировать стрелками, `Home`/`End`.

```powershell
powershell -NoP -Exec Bypass -File .\bootstrap.ps1 -Yes
```

С другим каталогом (например, на диске D:) — используйте **вместо** предыдущей строки:

```powershell
powershell -NoP -Exec Bypass -File .\bootstrap.ps1 -Yes -ProjectDir "D:\chunk-cutter-ppl-de"
```

По умолчанию проект ставится в `%USERPROFILE%\chunk-cutter-ppl-de`. В консоли видны
шаги `n/12`, имя и объём загрузки, ETA. Всё остальное — `installer/INSTALL.md`.

### 3. Что делать после установки

Установщик печатает итог: каталог проекта, Python, модели, `mcp-snippet.json` и
отчёт. Поддерживаемый агент — **Pi**, других пока нет. Правило копировать не нужно:
сервер сам находит `RULE.md`.

1. Откройте `%USERPROFILE%\.pi\agent\mcp.json` (если файла нет — создайте).
2. Скопируйте из `<каталог проекта>\mcp-snippet.json` запись `chunk-cutter-ppl-de` внутрь `mcpServers`.
3. Перезапустите Pi и проверьте запросом: «Разбей на блоки: Ich habe gestern in Berlin gearbeitet.»

Установщик **не** меняет конфиг Pi. Если сервер не виден:

```powershell
.\install.ps1 -Check mcp -Json
.\.venv\Scripts\python.exe scripts\run_checks.py --check mcp_probe --json
```

## Документы

| Файл | Что внутри |
|---|---|
| `RULE.md` | как резать: запреты и коды, длины, исключения, замеры |
| `SPEC.md` | что нужно, рамки, как устроено, как проверяем качество |
| `QUESTIONS.md` | только открытые вопросы к заказчику |
| `installer/INSTALL.md` | установка, параметры, коды, отчёты, офлайн, MCP, приёмка |
| `docs/merge-gate.md` | гейт мержа: правила, коды выхода, ограничения |
| `docs/flags.json` | единственный реестр флагов, шагов и кодов выхода |
| `LICENSE` | MIT |

Истории решений отдельным файлом нет: принятое воплощено в `RULE.md` и `rule/config.json`.
Что изменилось по релизам — в [GitHub Releases](https://github.com/ppogrebnoj/chunk-cutter-ppl-de/releases)
(теги `v*`); подробности — в issue/PR и `git log`. Версия текущего релиза —
`MCP-chunk-cutter-ppl-de/version.json`. Все отслеживаемые пути — ASCII; контракт проверяет
`scripts/check_ascii_tree.py`.

## Как запустить

Используйте `.venv\Scripts\python.exe` вместо системного `python`. Дефолтный каталог
моделей подставляет `_paths.py`, а `STANZA_RESOURCES_DIR` для сервера задаёт MCP-сниппет.

```bash
# нарезать одно предложение / страницу (битый текст чистится автоматически)
python rule/segment.py --text "Ich habe bei der Firma gearbeitet."
python rule/segment.py --file страница.txt
python rule/normalize.py --file страница.txt --show

# проверить разбивку: одну или всю разметку 51
python rule/validator.py --text "Ich habe bei der Firma gearbeitet." --blocks "Ich habe|bei der Firma gearbeitet."
python rule/validator.py --set bench/sets/heldout_51.jsonl

# пересобрать машинные наборы после правки разметки
python bench/build_sets.py

# гейты
python rule/smoke_test.py            # быстро, без Stanza
python rule/smoke_test.py --full     # живой прогон
python scripts/run_checks.py --list
python scripts/run_checks.py --check doctor --json
python scripts/run_checks.py --check mcp_probe --json
python scripts/check_ascii_tree.py
```

Числа правила живут только в `rule/config.json`: правка правила = правка JSON, не кода.

### Гейт мержа

Вердикт по PR (`MERGE` / `BLOCK` / `WAIT`), мерж не выполняется:

```bash
python scripts/merge_gate.py --pr N --json
```

Подробности — `docs/merge-gate.md`.

## Как пополнять разметку

1. Открыть `data/LIST_150.md`, разметить очередную часть слэшами: `… фраза / фраза …`.
2. Положить файл в `data/MARKUP_<N>.md` (образец — `data/MARKUP_51.md`).
3. Запустить `bench/build_sets.py` и валидатор; посмотреть расхождения правила с вами.

## Состояние

| | |
|---|---|
| правило | V4, `rule/config.json` v10 |
| F1 на 52 (настройка) / 51 (проверка) | **0.777 / 0.686** — приёмка, `smoke_test --full` |
| валидатор | 52/52 compliant; 45/51 (6 нарушений — `RULE.md` §5) |

Числа правила и объяснение исторического замера — `RULE.md` §4. Единственный источник
эталона приёмки — `rule/config.json` (`segment.measured`); `acceptance.py` читает оттуда.

## Лицензия

MIT, полный текст — `LICENSE` (© 2026 ppogrebnoj). Код, документация и разметка
(`data/`, `bench/sets/`) — на тех же условиях, с сохранением уведомления об авторстве.
Модели Stanza лицензию не переносят: их скачивает Stanford, в репозитории их нет.
