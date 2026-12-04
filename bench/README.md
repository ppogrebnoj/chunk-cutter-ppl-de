# bench — машинные наборы и их сборка

Стенд сравнения алгоритмов **архивирован** (Э4, #65): удалён с master, сохранён
в git-истории. Здесь остались только сборка наборов из разметки заказчика и сами наборы.

## Что осталось

| Файл | Что |
|---|---|
| `build_sets.py` | сборка `sets/corpus52.jsonl` и `sets/heldout_51.jsonl` из `data/MARKUP_52.md` / `data/MARKUP_51.md` (stdlib-only: json/os/re/sys) |
| `sets/corpus52.jsonl` | настройка правила (52 предложения, деловой стиль) |
| `sets/heldout_51.jsonl` | проверка правила (51 предложение, энциклопедические и новостные) |
| `sets/heldout_150.jsonl` | **заморожен**: слепок списка 150 без строителя (удалён в iter20); схема старая (`text`, `blocks: []`). При доразметке 99 — расширить `build_sets.py`. Данные будущей разметки не удаляем. |

```bash
python bench/build_sets.py                 # пересобрать наборы после правки разметки
python rule/validator.py --set bench/sets/heldout_51.jsonl
```

CI-гейт байт-в-байт (`smoke.yml`): `build_sets.py` + `git diff --exit-code -- bench/sets`.
Existence-чеки наборов — `rule/smoke_test.py` и `installer/lib/checks/doctor.py`.

## Возврат стенда (из git-истории)

Стенд (`core.py`, `scorers.py`, `run_bench.py`, `experiments.py`, `make_review.py`,
`analyze_gold.py`, `audit.py`, `pcache.py`, `results/best_params.json`) удалён в Э4.
Вернуть — из коммита до удаления:

```bash
git log --oneline -- bench/core.py          # найти коммит до удаления
git checkout <commit>^ -- bench/            # восстановить стенд
```

**Архив не самодостаточен — prerequisites возврата:**
- scorers S2/S3/S4 и `pcache`/`audit`/`analyze_gold` требуют **constituency-модель**
  Stanza сверх контрактных 5 процессоров (`tokenize,mwt,pos,lemma,depparse`);
- scorers S6–S13 требуют `transformers`/`sentence-transformers` и онлайн-загрузки
  моделей — против офлайн-принципа проекта;
- строитель `heldout_150` отсутствует (удалён в iter20);
- кэш оценок `bench/cache/` — gitignored, в истории его нет;
- `run_bench.py` заморожен и сломан (`f_q4` не определён, ключ `pp_inner` не существует).

Исторические замеры стенда зафиксированы в `RULE.md` §4 (0.684 на 51 против приёмочных
0.686 — разница в исправленном списке открывающих кавычек). Это история, не число приёмки.
