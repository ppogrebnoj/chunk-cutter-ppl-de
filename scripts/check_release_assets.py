# -*- coding: utf-8 -*-
"""Проверка: one-liner из README указывает на актуальные ассеты релиза.

Ловит корневую причину ручного прогона 27.11.2026: `releases/latest` --
старый тег v4.0.5, в bootstrap ещё нет standalone-доставки flags, а
source.zip собран до PR #15-#30. Проверяет через GitHub API (gh):

1. `bootstrap.ps1.sha256` совпадает с локальным `bootstrap.ps1`;
2. latest release == версия из MCP-chunk-cutter-ppl-de/version.json
   (публикация релиза отстаёт от пуша bump-коммита: ждём до --grace-seconds, за
   пределами grace это настоящий рассинхрон — exit 1);
3. ассет `bootstrap.ps1` в релизе имеет тот же SHA256, что и в master;
4. digest ассета `bootstrap.ps1.sha256` совпадает с локальным файлом;
5. `bootstrap.ps1` в теге релиза совпадает с master;
6. ассет `chunk-cutter-ppl-de-source.zip` присутствует;
7. `RELEASE_BODY.md` опубликован ассетом;
8. хеш bootstrap в теле релиза == digest ассета (без захардкоженного старого хеша);
9. тело релиза не содержит удалённый код `6`, коды совпадают с docs/flags.json;
10. сниппет в теле релиза копируем: `$b`/`$base`, две загрузки, проверка SHA256;
11. `$ReleaseTag` в master bootstrap == expected_tag (same-tag пин load-bearing);
12. ассет `chunk-cutter-ppl-de-source.zip.sha256` присутствует.

Выход: 0 -- всё совпадает, 1 -- рассинхрон (нужно опубликовать
новый релиз из master), 2 -- нет gh/сети/ошибка API.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION_JSON = ROOT / "MCP-chunk-cutter-ppl-de" / "version.json"


def gh_json(args: list[str], attempts: int = 3) -> dict:
    """gh api -> JSON, с небольшими ретраями на сетевые обрывы."""
    last = ""
    for i in range(attempts):
        p = subprocess.run(["gh", "api", *args], capture_output=True, text=True)
        if p.returncode == 0:
            try:
                return json.loads(p.stdout)
            except json.JSONDecodeError as exc:
                last = f"bad JSON: {exc}"
        else:
            last = (p.stderr or p.stdout).strip().splitlines()[-1] if (p.stderr or p.stdout) else "gh failed"
        if i + 1 < attempts:
            time.sleep(2)
    raise RuntimeError(last)


def gh_text(args: list[str], attempts: int = 3) -> str:
    """gh api -> чистый текст (для --jq '.content', где строка не в JSON)."""
    last = ""
    for i in range(attempts):
        p = subprocess.run(["gh", "api", *args], capture_output=True, text=True)
        if p.returncode == 0:
            return p.stdout
        last = (p.stderr or p.stdout).strip().splitlines()[-1]
        if i + 1 < attempts:
            time.sleep(2)
    raise RuntimeError(last)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def repo_slug() -> str:
    p = subprocess.run(["git", "-C", str(ROOT), "remote", "get-url", "origin"],
                       capture_output=True, text=True)
    url = p.stdout.strip() if p.returncode == 0 else ""
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?$", url)
    if m:
        return m.group(1)
    return "ppogrebnoj/chunk-cutter-ppl-de"


def tag_state(repo: str, name: str) -> bool | None:
    """Состояние тега на origin: True — есть, False — нет (404), None — неизвестно.

    None (сеть/API моргнул) трактуем как «возможно, релиз в процессе»: ждать
    безопаснее, чем дать ложный красный. 404 — это настоящий дрейф, ждать нечего.
    """
    def classify(exc: Exception) -> bool | None:
        # Только явный HTTP 404: голое «Not Found» от другого ресурса/слоя не должно
        # трактоваться как «тега нет» (тогда мы бы не ждали публикацию).
        msg = str(exc)
        if re.search(r"HTTP\s*404", msg, re.IGNORECASE):
            return False
        return None

    # 404 не ретраим (ждать бессмысленно); сетевой сбой — один повторный раунд
    # (3 попытки с внутренними паузами 2 с), затем None = «неизвестно, ждём».
    for attempts in (1, 3):
        try:
            gh_json([f"repos/{repo}/git/ref/tags/{name}"], attempts=attempts)
            return True
        except Exception as exc:  # noqa: BLE001
            state = classify(exc)
            if state is False:
                return False
    return None


def wait_for_release(fetch_latest, expected_tag: str, grace_seconds: int,
                     poll_seconds: int, in_flight: bool | None,
                     now=time.monotonic, sleep=time.sleep, note=None):
    """Ждать, пока latest станет expected_tag; in_flight=False => без ожидания.

    Возвращает (release|None, попытки, последняя причина). Вынесено из main ради
    юнит-тестов: ветки «тег есть/нет/неизвестно» иначе проверяются только вручную.
    """
    deadline = now() + (max(0, grace_seconds) if in_flight is not False else 0)
    attempt, last_reason, release = 1, "", None
    while True:
        try:
            release = fetch_latest()
            if release.get("tag", "") == expected_tag:
                break
            last_reason = f"latest={release.get('tag')!r} expected={expected_tag!r}"
        except Exception as exc:  # noqa: BLE001
            last_reason = str(exc)
        if now() >= deadline:
            break
        if note:
            note(attempt, last_reason, poll_seconds)
        sleep(max(1, poll_seconds))
        attempt += 1
    return release, attempt, last_reason


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", default=None, help="owner/repo; по умолчанию из git remote origin")
    ap.add_argument("--grace-seconds", type=int, default=600,
                    help="ждать публикации latest релиза (гонка с release.yml), сек; "
                         "применяется только если тег версии уже запушен")
    ap.add_argument("--poll-seconds", type=int, default=20, help="интервал опроса в grace, сек")
    ap.add_argument("--json", action="store_true", help="машинный вывод")
    args = ap.parse_args()

    results: list[tuple[bool, str, str]] = []

    def check(ok: bool, name: str, detail: str = "") -> None:
        results.append((bool(ok), name, detail))

    version = json.loads(VERSION_JSON.read_text(encoding="utf-8"))["server_version"]
    expected_tag = f"v{version}"
    local_boot = (ROOT / "bootstrap.ps1").read_bytes()
    local_hash = sha256(local_boot)
    sha_file = (ROOT / "bootstrap.ps1.sha256").read_text(encoding="utf-8")
    want_in_file = sha_file.split()[0].lower()

    check(local_hash == want_in_file, "local bootstrap hash == bootstrap.ps1.sha256",
          f"file={want_in_file} local={local_hash}")

    # Same-tag пин: bootstrap ставит исходники своего тега, поэтому $ReleaseTag
    # обязан совпадать с версией version.json (иначе дрейф константы невидим).
    boot_text = local_boot.decode("utf-8", errors="replace")
    m_tag = re.search(r"\$ReleaseTag\s*=\s*'([^']+)'", boot_text)
    boot_tag = m_tag.group(1) if m_tag else ""
    check(boot_tag == expected_tag, "bootstrap $ReleaseTag == version.json",
          f"bootstrap={boot_tag or 'н/д'} expected={expected_tag}")

    repo = args.repo or repo_slug()
    latest_args = [f"repos/{repo}/releases/latest",
                   "--jq", "{tag:.tag_name, body:.body, "
                   "assets:[.assets[]|{name,digest,id}]}"]
    # Grace-поллинг: пуш bump-коммита/тега опережает публикацию релиза в release.yml
    # на длительность acceptance + release (~3 мин, замер v4.1.5: 3m12s). Ждём только
    # когда тег уже запушен; тег отсутствует — настоящий дрейф, падаем сразу; состояние
    # тега неизвестно (сеть) — ждём, чтобы не дать ложный красный.
    state = tag_state(repo, expected_tag)
    if state is False:
        print(f"tag {expected_tag} is not on origin: no release in flight, "
              f"not waiting (version.json без тега — настоящий дрейф)", file=sys.stderr)
    elif state is None:
        print(f"tag {expected_tag}: gh api did not answer, assuming release in flight "
              f"and waiting up to {max(0, args.grace_seconds)}s", file=sys.stderr)
    release, attempt, last_reason = wait_for_release(
        lambda: gh_json(latest_args, attempts=1), expected_tag,
        args.grace_seconds, args.poll_seconds, state,
        note=lambda a, reason, poll: print(
            f"release {expected_tag} is not latest yet ({reason}); "
            f"retry in {max(1, poll)}s [attempt {a}]", file=sys.stderr))
    if release is None:
        print(f"ERROR: gh api: {last_reason}", file=sys.stderr)
        return 2
    tag = release.get("tag", "")
    assets = {a["name"]: a for a in release.get("assets", [])}
    body = release.get("body") or ""

    check(tag == expected_tag, "latest release == version.json",
          f"latest={tag} expected={expected_tag}" + (f" (после попытки {attempt})" if attempt > 1 else ""))

    rel_boot = assets.get("bootstrap.ps1", {})
    digest = (rel_boot.get("digest") or "").lower()
    check(digest == f"sha256:{local_hash}", "release bootstrap.ps1 digest == master",
          f"release={digest or 'н/д'} master=sha256:{local_hash}")

    sha_asset = assets.get("bootstrap.ps1.sha256")
    if sha_asset:
        expected_sha_digest = f"sha256:{sha256((ROOT / 'bootstrap.ps1.sha256').read_bytes())}"
        actual_sha_digest = (sha_asset.get("digest") or "").lower()
        check(actual_sha_digest == expected_sha_digest,
              "release bootstrap.ps1.sha256 digest == master",
              f"release={actual_sha_digest or 'н/д'} master={expected_sha_digest}")
    else:
        check(False, "release bootstrap.ps1.sha256 asset exists", "ассет отсутствует")

    check("chunk-cutter-ppl-de-source.zip" in assets, "source.zip asset exists")
    check("chunk-cutter-ppl-de-source.zip.sha256" in assets, "source.zip.sha256 asset exists")
    check("RELEASE_BODY.md" in assets, "RELEASE_BODY.md asset exists")

    # Тело релиза обязано быть сгенерировано из фактов, а не из старого шаблона.
    body_match = re.search(r"SHA256 bootstrap\.ps1:\s*([0-9a-f]{64})", body, re.I)
    body_hash = body_match.group(1).lower() if body_match else ""
    check(body_hash == local_hash,
          "release body bootstrap hash == asset digest",
          f"body={body_hash or 'н/д'} asset=sha256:{local_hash}")

    stale6 = any(re.search(p, body) for p in (
        r"(?i)\b(?:code|код)\s*6\b",
        r"(?<!([\d.]))6\s*:",
        r"0\s*/\s*2\s*/\s*3\s*/\s*4\s*/\s*6",
    ))
    check(not stale6, "release body has no removed exit code 6")

    registry = json.loads((ROOT / "docs" / "flags.json").read_text(encoding="utf-8"))
    expected_codes = [f"{k}: {v}" for k, v in
                      sorted(registry.get("exit_codes", {}).items(), key=lambda kv: int(kv[0]))]
    missing_codes = [c for c in expected_codes if c not in body]
    check(bool(expected_codes) and not missing_codes,
          "release body exit codes == docs/flags.json",
          f"missing={missing_codes}")

    snippet_ok = (
        re.search(r"\$b(?:ase)?\s*=\s*", body) is not None
        and re.search(r"curl\.exe[^\n]*-o bootstrap\.ps1\b", body) is not None
        and re.search(r"curl\.exe[^\n]*-o bootstrap\.ps1\.sha256", body) is not None
        and "Get-FileHash" in body
        and "-File .\\bootstrap.ps1" in body
    )
    check(snippet_ok, "release body snippet is copy-paste runnable")

    try:
        encoded = gh_text([f"repos/{repo}/contents/bootstrap.ps1?ref={tag}", "--jq", ".content"])
        tagged_hash = sha256(base64.b64decode("".join(encoded.split())))
    except Exception as exc:
        tagged_hash = f"ERROR: {exc}"
    check(tagged_hash == local_hash, f"bootstrap.ps1 in tag {tag} == master",
          f"tag={tagged_hash} master={local_hash}")

    ok = sum(1 for good, _, _ in results if good)
    if args.json:
        print(json.dumps({"ok": ok == len(results), "passed": ok, "total": len(results),
                          "expected_tag": expected_tag, "latest_tag": tag,
                          "checks": [{"ok": g, "name": n, "detail": d} for g, n, d in results]},
                         ensure_ascii=False, indent=2))
    else:
        for good, name, detail in results:
            print(("PASS " if good else "FAIL ") + name + ((" — " + detail) if detail else ""))
        print(f"\nИТОГ: {ok}/{len(results)}")

    if ok != len(results):
        print("\nЛечение: опубликовать новый релиз из master (новый тег + ассеты bootstrap/source),\n"
              "затем обновить $ReleaseTag в bootstrap.ps1 и пересобрать RELEASE_BODY.md из фактов.",
              file=sys.stderr)
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
