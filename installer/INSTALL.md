# Установка и управление (Windows x64)

Текущий контракт. Версия MCP-сервера и релиза берётся из
`MCP-chunk-cutter-ppl-de/version.json` (сейчас `4.1.1`).

Этот файл, `requirements.txt` и `requirements.lock` лежат в `installer/`.
`bootstrap.ps1.sha256` лежит рядом с `bootstrap.ps1` в корне; в релизе он публикуется
плоским ассетом рядом с установщиком.

## Архитектура установки

```text
bootstrap.ps1            entry: доставить исходники, передать флаги, вернуть код
installer/install.ps1    оркестратор: список шагов и вызовы Invoke-Step*
installer/lib/*          библиотеки и шаги (env, download, state, progress, steps/*)
```

Корневой `install.ps1` — публичный forwarder на оркестратор; `scripts/all.ps1` удалён.
Порядок шагов и реестр флагов — `docs/flags.json` (или `-Check capabilities`).

## 0. PowerShell: что реально нужно

Требования: Windows x64 и **Windows PowerShell 5.1** — он есть на любой Windows и его
достаточно для чистого прогона. `bootstrap.ps1` намеренно запускается через `powershell`, а не
через `pwsh`: иначе получается замкнутый круг «pwsh ставит pwsh». Шаг `powershell` при отсутствии
7.7 даёт `SKIP`, а не `FAIL`; рекомендованный режим для интерактивной работы и CI — PowerShell
7.7+ (`pwsh`).

Если нужен PowerShell 7 **для всех пользователей**, откройте Windows PowerShell 5.1 **от имени
администратора** и вставьте одну строку:

```powershell
$rel = Invoke-RestMethod -Uri "https://api.github.com/repos/PowerShell/PowerShell/releases/latest"; $asset = $rel.assets | Where-Object { $_.name -match '^PowerShell-.*-win-x64\.zip$' } | Select-Object -First 1; if (-not $asset) { throw 'win-x64 zip not found' }; curl.exe -fL --retry 4 --retry-all-errors --retry-delay 2 -o "$env:TEMP\ps-latest.zip" $asset.browser_download_url; if ($LASTEXITCODE -ne 0) { throw "download failed: $LASTEXITCODE" }; $d = "$env:ProgramFiles\PowerShell\7"; New-Item -ItemType Directory -Force $d | Out-Null; Expand-Archive "$env:TEMP\ps-latest.zip" -DestinationPath $d -Force; $p = [Environment]::GetEnvironmentVariable('Path', 'Machine'); if ($p -notlike "*$d*") { [Environment]::SetEnvironmentVariable('Path', "$p;$d", 'Machine') }; & "$d\pwsh.exe" -v
```

Пакет распаковывается в `C:\Program Files\PowerShell\7`, каталог добавляется в системный `Path`;
новые сессии увидят `pwsh`. `releases/latest` не включает preview; на момент написания это v7.7.0.

Если прав администратора нет — per-user MSIX, тоже одна строка:

```powershell
$rel = Invoke-RestMethod -Uri "https://api.github.com/repos/PowerShell/PowerShell/releases/latest"; $asset = $rel.assets | Where-Object { $_.name -match '^PowerShell-.*\.msixbundle$' } | Select-Object -First 1; if (-not $asset) { throw 'msixbundle not found' }; curl.exe -fL --retry 4 --retry-all-errors --retry-delay 2 -o "$env:TEMP\ps-latest.msixbundle" $asset.browser_download_url; if ($LASTEXITCODE -ne 0) { throw "download failed: $LASTEXITCODE" }; Add-AppxPackage -Path "$env:TEMP\ps-latest.msixbundle"; pwsh -v
```

У `Add-AppxPackage` на Windows 11 24H2+ **нет `-AllUsers`**, поэтому MSIX-вариант только для
текущего пользователя; он также не поддерживает remoting и запись в `$PSHOME`.

Затем закрыть окно и открыть **PowerShell 7** из меню Пуск:

```powershell
pwsh -v
```

Проверка окружения перед установкой проекта:

```powershell
powershell -NoProfile -Command '$PSVersionTable.PSVersion.ToString()'   # 5.1.xxxx (достаточно)
pwsh -NoProfile -Command '$PSVersionTable.PSVersion.ToString()'         # 7.7.0, если установлен
```

### 0.1 Что пропущено на чистой машине и как доустановить

Шаги `winget` и `powershell` дают `SKIP` — это ожидаемо и **не** меняет итоговый `code=0`.

**winget (App Installer).** Проверка: `winget --version`. Надёжный путь — Store:

```powershell
Start-Process "ms-windows-store://pdp/?productid=9NBLGGH4NNS1"
```

Или прямая загрузка и установка — вставьте **две строки** (не объединяйте их знаком `+`):

```powershell
curl.exe -fL --retry 4 --retry-all-errors --retry-delay 2 -o "$env:TEMP\AppInstaller.msixbundle" https://aka.ms/getwinget
if ($LASTEXITCODE -eq 0) { Add-AppxPackage -Path "$env:TEMP\AppInstaller.msixbundle" }
```

Если `Add-AppxPackage` отказал из-за недостающих зависимостей, используйте Store-вариант выше.

Ещё один вариант — **официальный PowerShell-путь Microsoft** через модуль `Microsoft.WinGet.Client`. Он описан в документации для Windows Sandbox и troubleshooting; Store-приложение не нужен: командлет сам качает bundle App Installer и зависимости с GitHub/`aka.ms`. Вставьте **одну строку** в PowerShell **от имени администратора** и нажмите Enter:

```powershell
Install-PackageProvider -Name NuGet -Force | Out-Null; Install-Module -Name Microsoft.WinGet.Client -Force -Repository PSGallery | Out-Null; Repair-WinGetPackageManager -AllUsers; winget --version
```

Без прав администратора (per-user) — тоже одна строка:

```powershell
Install-PackageProvider -Name NuGet -Force -Scope CurrentUser | Out-Null; Install-Module -Name Microsoft.WinGet.Client -Force -Repository PSGallery -Scope CurrentUser | Out-Null; Repair-WinGetPackageManager -Force -Latest; winget --version
```

Если PowerShell запросит доверие к PSGallery, сначала выполните `Set-PSRepository -Name PSGallery -InstallationPolicy Trusted`. Командлет делает запросы к GitHub API без токена (есть лимит), поэтому при частых прогонах задайте `GH_TOKEN`. Для автоматического чистого прогона этот путь не используется: winget опционален и `SKIP` не меняет `code=0`.

**PowerShell 7.** Проверка: `pwsh -v`. По умолчанию — последняя стабильная версия ZIP machine-wide через GitHub API, одна строка, см. §0; без прав администратора — per-user MSIX оттуда же:

```powershell
$d = "$env:LOCALAPPDATA\Programs\PowerShell\7.7.0"
New-Item -ItemType Directory -Force $d | Out-Null
curl.exe -fL --retry 4 --retry-all-errors --retry-delay 2 -o "$env:TEMP\ps77.zip" https://github.com/PowerShell/PowerShell/releases/download/v7.7.0/PowerShell-7.7.0-win-x64.zip
if ($LASTEXITCODE -eq 0) { Expand-Archive "$env:TEMP\ps77.zip" -DestinationPath $d -Force; & "$d\pwsh.exe" -v }
```

`bootstrap.ps1` намеренно запускается из Windows PowerShell 5.1: иначе получается замкнутый круг «pwsh ставит pwsh». Команда из issue #12 с `pwsh` — устаревшая формулировка.

## 1. Установка в два шага

На чистой машине достаточно `bootstrap.ps1` из последнего релиза. Хеш файла сверяется с
`bootstrap.ps1.sha256`, который лежит **в том же релизе рядом с установщиком**; в README
значение хеша не публикуется. `-Json` намеренно не используется.

**Шаг 1 — скачать и сверить, установка не запускается:**

```powershell
$b = "https://github.com/ppogrebnoj/chunk-cutter-ppl-de/releases/latest/download"
curl.exe -fsSL --retry 4 --retry-all-errors -o bootstrap.ps1 "$b/bootstrap.ps1"
curl.exe -fsSL --retry 4 --retry-all-errors -o bootstrap.ps1.sha256 "$b/bootstrap.ps1.sha256"
if ($LASTEXITCODE) { throw 'download failed' }
if ((Get-FileHash .\bootstrap.ps1 -Algorithm SHA256).Hash.ToLowerInvariant() -ne ((Get-Content .\bootstrap.ps1.sha256 -Raw).Trim() -split '\s+')[0].ToLowerInvariant()) { throw 'SHA256 mismatch' } else { 'SHA256 OK' }
```

**Шаг 2 — вставить одну строку, поправить путь при нужде и нажать Enter:**

```powershell
powershell -NoP -Exec Bypass -File .\bootstrap.ps1 -Yes
```

С другим каталогом — вместо предыдущей строки:

```powershell
powershell -NoP -Exec Bypass -File .\bootstrap.ps1 -Yes -ProjectDir "D:\chunk-cutter-ppl-de"
```

`-Yes` разрешает установку компонентов; без него шаги с системными изменениями дают `BLOCK`.
По умолчанию проект ставится в `%USERPROFILE%\chunk-cutter-ppl-de`; относительный путь
считается от текущего каталога. `-ProjectDir` — bootstrap-only: оркестратор определяет
`Root` по своему расположению внутри этого каталога.

Без `-Json` доставка показывает `[доставка n/8]`, установщик — свои `[n/11]`; это разные
счётчики. Видны имя шага, объём загрузки, ETA/curl-прогресс и живой пульс долгих шагов.
`-Json` оставляет stdout машинным (для агентов/CI).

Бутстрап:

1. проверяет `AMD64` и 64-битный PowerShell (иначе код `4`, загрузки не начинаются);
2. standalone-ветка (нет локального `installer\`) берёт `installer\lib\flags.ps1` **и** `docs\flags.json`
   из **своего тега** релиза, а не из `master`, с `--retry-all-errors`; отказ любой загрузки —
   `5/DELIVERY` с именем файла и причиной curl, повтор — той же командой;
3. скачивает `chunk-cutter-ppl-de-source.zip` из `releases/latest/download`, проверяет `SHA256`
   и распаковывает каталог с `installer\install.ps1` (`-Path` с `*`; `-LiteralPath` тут не работает);
4. winget опционален: нет App Installer → шаг даёт `SKIP`, а не `FAIL rc=3`;
5. вызывает `install.ps1`, передавая параметры вызова без изменений (для полного прогона сам
   добавляет `-Yes`, если не задан `-Check`).

Если репозиторий уже есть, можно вызвать `install.ps1` напрямую:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -Yes
```

Минимальный набор шагов (без winget, приёмки и doctor) — быстрее и без лишних сетевых
зависимостей:

```powershell
.\install.ps1 -Steps "python,git,deps,models,snippet" -Yes -Force
```

Список шагов `-Steps` — строка через запятую; в PowerShell 7 её надо **закавычить**,
иначе массив приходит одним аргументом и установщик отвечает «неизвестный шаг» (код `4`).
Шаг `git` для ZIP-копии выполняет `git init`/`fetch`/`reset --mixed` в каталоге проекта
и ставит `pre-commit` hook, поэтому запускать установщик можно из любого каталога.

`install.ps1` — публичный интерфейс; `scripts/all.ps1` удалён, используйте `install.ps1`. Неизвестный параметр даёт код `4`.

## 2. Что ставится

| Компонент | Источник | Версия / configuration |
|---|---|---|
| winget (App Installer) | опционально; установщик не требует | нет → `SKIP`, прямых загрузок достаточно |
| Python | официальный `python-3.15.2-amd64.exe` | 3.15.2 x64, per-user: реестр `PythonCore\3.15`, `py launcher`, `PATH`, «Установка и удаление программ» |
| Git | winget `Git.Git` или git-scm.com | последний стабильный |
| Пакеты | PyPI, `installer/requirements.lock` | `--only-binary=:all:`, компилятор не нужен; `pip check` + сверка версий через `importlib.metadata` |
| Модели Stanza | StanfordNLP / Hugging Face | `tokenize,mwt,pos,lemma,depparse` (5 процессоров, 8 каталогов в `de`), ≈315 МБ, **без `de/default.zip`**; каталог `<root>\.stanza\models`, переопределяется `STANZA_RESOURCES_DIR`; `-Models` добавляет `ner`/`sentiment`/`all` |
| MCP-клиент | клиент человека | запись в конфиг (`mcp.json` и аналоги) выполняет человек; установщик его не трогает |

Проверка достаточности колёс одной командой:

```powershell
python -m pip install --dry-run --only-binary=:all: -r installer/requirements.lock
```

`rc 0` = зависимости готовы. Если dry-run указывает на sdist, установщик называет пакет и
возвращает `fix_cmd` (обновить пин до версии с колесом `cp315-win_amd64`; например,
`PyYAML 6.0.4` подходит, `6.0.3` — нет).

## 3. Машинный контракт

### Параметры

Полный реестр — `docs/flags.json`; `-Check capabilities -Json` выдаёт его же.

| Ключ | Назначение |
|---|---|
| `-Yes` | разрешить установку системного софта и связанные шаги |
| `-Check <область>` | только чтение: `inventory`, `doctor`, `models`, `acceptance`, `mcp_probe`, `server_check`, `plan`, `mcp`, `status`, `capabilities` |
| `-Acceptance` | приёмка с F1 |
| `-Json`, `-ProgressJson` | финальный JSON и NDJSON-поток в stdout (в файл поток пишется всегда). Для работы руками лучше без `-Json`: в этом режиме на экране живая строка прогресса |
| `-ProjectDir` | bootstrap-only: каталог разворачивания проекта, по умолчанию `%USERPROFILE%\chunk-cutter-ppl-de` |
| `-ArtifactDir`, `-Python`, `-TargetDir`, `-ModelsDir` | каталоги и явный интерпретатор |
| `-Models`, `-OfflineKit`, `-Steps`, `-Resume`, `-Force` | дополнительные процессоры, офлайн-набор, выбор/продолжение шагов |
| `-Repair`, `-Uninstall`, `-Update`, `-CheckUpdates`, `-RaisePython`, `-MakeOfflineKit` | жизненный контур |

Сетевые настройки передаются переменными окружения процесса: `HTTP_PROXY` / `HTTPS_PROXY`
(curl, pip), `HF_ENDPOINT` (зеркало Hugging Face), `PIP_CACHE_DIR`, `HF_HOME`.

### Режимы только чтения

```powershell
.\install.ps1 -Check inventory -Json       # что есть на машине, у каждой позиции — fix
.\install.ps1 -Check doctor -Json          # код 0 на установленной машине
.\install.ps1 -Check models -Json          # ресурсы Stanza по манифесту
.\install.ps1 -Check acceptance -Json      # полная приёмка (~51 с)
.\install.ps1 -Check mcp_probe -Json       # живой MCP-сервер (~12 с тёплый прогон)
.\install.ps1 -Check server_check -Json    # статическая диагностика сервера (AST, правило, модели)
.\install.ps1 -Check plan -Json            # какие шаги будут выполнены
.\install.ps1 -Check mcp -Json             # валидность сниппета и причина «клиент не видит сервер»
.\install.ps1 -Check status -Json          # сводка по install-report.json
.\install.ps1 -Check capabilities -Json    # реестр параметров
```

Эти режимы не пишут install-report/progress и не меняют реестр/переменные окружения.
Медленные проверки могут оставлять `server.log` и `__pycache__` — это их собственные
побочные эффекты, а не запись отчёта установщика.

`-Check doctor` сначала смотрит `.venv`, затем явный `-Python`. Неканонические флаги
дают `code 4` (неизвестный параметр).

### Долгие шаги и прогресс

`deps` (pip install torch/stanza, ~800 МБ) и `models` (315 МБ) идут минутами. Перед каждым
шагом печатается `[n/11] <step> · start`, во время долгих шагов раз в ~0.5–1 с обновляется
пульс (спиннер `|/-\`); шаг считается живым, пока строка обновляется.

Прогресс виден двумя способами:

- без `-Json` — обновляющаяся строка в консоли (`[7/11] deps · pip install · / · ETA …`);
- `-Json -ProgressJson` — NDJSON-события в stdout, по одному на тик, с `AutoFlush`, то есть
  в реальном времени, а не в конце.

Каждый тик пульса пишется и в `.tmp\progress.ndjson` — это heartbeat. Потоки долгого
подпроцесса идут в `<шаг>.stdout.log` / `<шаг>.stderr.log`; если шаг завис, пульс
останавливается, а в логе видна последняя строка вывода.

### Коды выхода

| Код | Значение | Действие агента |
|---|---|---|
| 0 | Установка завершена и проверена; регистрация MCP остаётся человеку | выполнить `next_action.command`, если заполнен |
| 2 | Нужен компонент, автоматического пути нет | выполнить `blockers[].fix_cmd` |
| 3 | Шаг упал, `retryable: true` | выполнить `next_action.command` |
| 4 | Ошибка скрипта/среды, не-x64, неизвестный параметр | эскалация |
| 5 | DELIVERY: исходник/ассет недоставлен до `installer\install.ps1` | повторить загрузку релиза |

Каждый шаг автономен: падение одного не прерывает независимые шаги.

### Артефакты и отчёт

Всё создаваемое лежит в `-ArtifactDir` (по умолчанию `<проект>\.tmp`) под фиксированными
именами: `install.log`, `progress.ndjson`, `install-report-precheck.json`,
`install-report.json`, `mcp-snippet.json` (копия — в корне проекта). Параллельные
прогоны разделяет mutex.

Честный чистый прогон (без `-Resume` и без ручных действий) должен удовлетворить чек-листу:

- 11 шагов из `docs/flags.json` (`winget,powershell,python,git,workspace,venv,deps,models,snippet,doctor,acceptance`) присутствуют в отчёте, каждый `OK` или `SKIP`, итог `code=0`;
- `stderr` пуст, `progress.ndjson` построчно парсится, `mcp-snippet.json` есть и в артефактах, и в корне;
- `doctor` — 18 OK / 0 WARN / 0 FAIL, `acceptance` — `PASS`, F1 `0.777 / 0.686`;
- `inventory` не даёт ложных required-провалов (`project_venv=OK`);
- хеш `bootstrap.ps1` из релиза совпадает с посчитанным локально; артефакты копируются вместе с хешами.

Доказательство чистого прогона v4.0.6 — issue #14 и PR #15–#24 (артефакты, хеши
и история исправлений там); отдельный отчёт в репозитории не хранится.
Последняя проверка после чистки репозитория — attempt-6 (27.11.2026, `master @ b1e28fe`):
`code=0`, 11/11 OK/SKIP, doctor 18/0/0, F1 `0.777 / 0.686`, `verify-run.py` 17/17
(merge_gate не применялся: нет открытого PR); хеши и детали — комментарий в issue #14.
Локальный runbook чистого прогона — `D:\common\PROMPT-clean-install.md` (вне репозитория):
откат VM к `Snapshot 1`, bootstrap на чистой машине, сбор артефактов и `verify-run.py`.
Проверка выполняется по запросу; результат фиксируется в issue #14. Доступы к VM хранятся
только в локальном runbook, в репозиторий не переносятся.

`-Resume` — только продолжение после сбоя; отчёт с шагами `resume: already done` **не является
доказательством чистого прогона**.

На каждый шаг пишутся три файла: `<шаг>.log` (сводный — команда и весь вывод),
`<шаг>.stdout.log` и `<шаг>.stderr.log` (потоки процесса по отдельности, наполняются
по ходу работы). По размеру этих файлов heartbeat показывает, что шаг жив.

Структура шага: `id, status, seconds, phase, rc, detail, remedy, retryable, next_cmd, bytes`.
Итог: `code, ok, arch, mode, mcp_registration, report_path,
mcp_snippet_path, python_path, stanza_resources, steps[], blockers[], failures[],
next_action, sizes, timings, acceptance`.

## 4. Сеть, офлайн и объёмы

Загрузки идут с ретраями, `-4`, `--http1.1`, `-C -`, фоллбэком `Invoke-WebRequest`,
зеркалами (`HF_ENDPOINT`, `KI_DOWNLOAD_MIRRORS`) и проверкой SHA256. Preflight делает
Range GET по фактическим ассетам. Обрывы TLS (`10054`, reset) переживаются повтором шага:
после `-Resume` готовые шаги дают `SKIP`, итоговый код остаётся `0`.

Офлайн-набор (архив репозитория + колёса + модели + SHA256):

```powershell
.\install.ps1 -MakeOfflineKit -Yes       # собрать в ArtifactDir
.\install.ps1 -OfflineKit <zip> -Yes     # установить из набора
```

Базовые объёмы фиксируются в полях отчёта `sizes`: пакеты ≈170 МБ, модели ≈315 МБ.

## 5. MCP и приёмка

Установщик создаёт `mcp-snippet.json` (UTF-8 без BOM, кириллица в `\uXXXX`, абсолютные
пути) с записью `chunk-cutter-ppl-de` и `env: { PYTHONUTF8: "1", STANZA_RESOURCES_DIR: <путь> }`.
`RULE_ROOT` сервер определяет сам. Конфиг MCP-клиента установщик не пишет: человек
добавляет запись из сниппета и перезапускает клиент. Если сервер не видит правило, он
пишет в журнал причину и фактический `RULE_ROOT`, а каждый ответ инструмента содержит
поле `rule_status`.

Шимы для запуска сервера и скриптов создаёт шаг `snippet` в корне проекта:
`python.cmd` (cmd.exe) и `use.ps1` (PowerShell); оба подставляют `STANZA_RESOURCES_DIR`
и абсолютный путь к интерпретатору из `.venv`. До установки их нет (они в `.gitignore`).

Проверка сервера без запущенного клиента:

```powershell
.\python.cmd scripts\run_checks.py --check server_check --json
.\python.cmd scripts\run_checks.py --check mcp_probe --json
```

Список инструментов сервера: `parse_german`, `segment_german`, `check_segmentation`,
`rule_self_test`, `rule_info`, `pipeline_info`. `server_check` разбирает и декораторы, и
динамическую регистрацию в `main()`, поэтому видит все шесть.

Приёмка:

```powershell
.\install.ps1 -Acceptance -Json
```

Прогоняются `doctor`, smoke fast/full, валидаторы (`corpus52` 52/52, `heldout_51` 45/51),
`mcp_probe`; в отчёт попадают F1 и вердикт. Эталон F1: `0.777 / 0.686`.

## 6. Повторные прогоны

```powershell
.\install.ps1 -Resume -Steps models -Yes
.\install.ps1 -Repair -Yes
.\install.ps1 -Update -Yes
.\install.ps1 -Uninstall -Force -Yes
```

Шаг `venv` создаёт `.venv`, шаг `deps` ставит пакеты туда (`mode: "venv"`).
`-Force` включает только потенциально разрушительные/сетевые операции: `git fetch` с таймаутом
90 с и `git reset --mixed`, удаление моделей, uninstall. Для ZIP-копии без `.git` он **не нужен**:
`workspace` сам делает `git init`, добавляет `origin` и ставит хук
`rule\git-hooks\pre-commit` (только LF). Повторный `models` при на месте даёт `SKIP`.

Финальный gate по PR можно запускать без `gh`: `scripts\merge_gate.py` при отсутствии `gh`
переключается на публичный REST API (`GH_TOKEN`/`GITHUB_TOKEN` — опционально):

```powershell
.\.venv\Scripts\python.exe scripts\merge_gate.py --pr <номер> --repo ppogrebnoj/chunk-cutter-ppl-de --explain
```

Вердикт `MERGE:all_checks_success` / `BLOCK` / `WAIT`; скрипт ничего не мержит.

## 7. Проверки в CI

```powershell
powershell -File scripts\tests\test-contract.ps1
python -m compileall -q scripts rule bench MCP-chunk-cutter-ppl-de
```

Контрактный тест проверяет: неизвестный параметр → код `4`, `-Check` не пишет файлы,
`-Check capabilities` совпадает с `docs/flags.json`, отчёт имеет обязательные поля, NDJSON построчно парсится, `-Resume` даёт
`SKIP`, нормализация архитектуры работает.

Версию релиза задаёт `installer/install_tools/release.ps1` из первого заголовка
`MCP-chunk-cutter-ppl-de/version.json`: тег `v<версия>`, ассеты `bootstrap.ps1`,
`bootstrap.ps1.sha256`, `chunk-cutter-ppl-de-source.zip(.sha256)`.

## 8. Регулярная проверка обновлений (deps-watch)

Workflow `.github/workflows/deps-watch.yml` раз в неделю (пн 06:00 UTC) или по кнопке
`workflow_dispatch` собирает отчёт по **всем 62 позициям** `installer/requirements.lock`:
`current` ↔ `latest` с PyPI и отдельный блок колёс под Python 3.15 `win_amd64`.
Никаких триггеров `push`/`pull_request`, коммитов и авто-PR: это info-прогон.

Где смотреть:

- постоянный issue **«📦 Обновления зависимостей — только информация»** — таблица между
  маркерами `<!-- deps-report:start -->` / `<!-- deps-report:end -->`; если набор обновлений
  не изменился (hash отчёта тот же), issue и коммент не трогаются;
- `$GITHUB_STEP_SUMMARY` и artifact `deps-update-report` (`deps-update.md`, `deps-update.json`).

PyPI недоступен → строка «нет данных», `::warning::` и `exit 0`; реальная проблема
с колёсами под 3.15 остаётся failure. GitHub может задерживать scheduled-запуски и
отключать их после 60 дней без активности — используйте `workflow_dispatch`.

Обновлять зависимости **вручную**: правится `installer/requirements.txt` и
`installer/requirements.lock`, затем локально проверяются колёса и контракт:

```powershell
python installer/install_tools/pins.py
python installer/install_tools/pins.py --report --out-md .tmp\deps-update.md --out-json .tmp\deps-update.json
python -m unittest discover -s scripts/tests -p 'test_pins*.py'
powershell -NoProfile -File scripts\tests\test-contract.ps1
```

`bench/results/deps.json` — ручной снимок для MCP-сервера, его обновляет разработчик
командой `python installer/install_tools/pins.py --write bench/results/deps.json` вместе
с решением об апдейте. В `pipeline_info().updates` сервер показывает `as_of` и поле
`stale: true`, если снимок старше 14 дней.
