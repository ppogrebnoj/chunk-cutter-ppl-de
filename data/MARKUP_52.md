# Корпус 52 — переразбивка под новые решения

**Зачем этот файл.** Это ваши прошлые 52 разбивки (145 блоков). Они создавались, когда
действовали старые правила: минимум 3 слова, рез после служебного слова разрешён,
рез внутри предложной группы разрешён. Вы решили **включить эти 52 в работу и переразбить под новые правила**. Это первая половина «учебного» набора
(вторая — 150 предложений, `data/LIST_150.md`).

**Как размечать.** Принципы и точные правила — в `RULE.md` (`/` = пауза).
Коротко:

1. Читайте предложение **вслух**.
2. Там, где делаете паузу для вдоха или смыслового ударения, ставьте ` / ` (пробел, слэш, пробел).
3. Результат пишите в строку `→` под предложением.
4. Ничего не исправляйте в тексте (ни порядок слов, ни кавычки, ни опечатки).
5. Если пауза не нужна — оставьте строку `→` пустой (это значит «один блок»).
6. Сомнительное место — ` /? `.
7. Если старая разбивка кажется вам неправильной — не воспроизводите её, разметьте заново.

**Пример:**

```
**[ПРИМЕР]** 7 слов · было блоков: 3
Ich habe bei der Firma „Paritet-K“ gearbeitet.
→ Ich habe / bei der Firma „Paritet-K“ gearbeitet.
```

Ориентир: 52 предложения ≈ 40–60 минут. Можно частями, по разделам.

**Что будет потом.** Я прогоню вашу новую разметку через судью и покажу, где правило
с вами не согласно. Размечайте **не глядя** на старые разбивки (они остаются в git-истории).

---

## итерация 1 — первый кейс (нарезка «по 6 слов») — 1 шт.

**[iter1-umfassen-heizung]** 18 слов · было блоков: 4
Meine Dienstleistungen umfassen nicht nur die Arbeit an Heizungsanlagen, sondern auch die komplette Installation von Wasser- und Abwassersystemen.
→ Meine Dienstleistungen umfassen / nicht nur die Arbeit / an Heizungsanlagen, / sondern auch / die komplette Installation / von Wasser- und Abwassersystemen.

## итерация 3 — придаточное и «dann» — 2 шт.

**[iter3-c5-weil]** 7 слов · было блоков: 2
Ich weiß es, weil er müde ist.
→ Ich weiß es, / weil er müde ist.

**[iter3-c4-dann]** 5 слов · было блоков: 1
Er kam dann nach Hause.
→ Er kam / dann nach Hause.

## итерация 4 — пакет S1–S6 (TRUNC, cop, dass) — 6 шт.

**[iter4-s1-geschaeftsidee]** 6 слов · было блоков: 2
Heute möchte ich meine Geschäftsidee vorstellen.
→ Heute möchte ich / meine Geschäftsidee vorstellen.

**[iter4-s2-sanitaer-trunc]** 13 слов · было блоков: 3
In meinem Heimatland habe ich als Selbstständiger im Bereich Sanitär- und Heizungstechnik gearbeitet.
→ In meinem Heimatland habe ich / als Selbstständiger / im Bereich / Sanitär- und Heizungstechnik gearbeitet.

**[iter4-s3-heizungsanlagen]** 15 слов · было блоков: 3
Mein Service umfasst die Installation, Wartung und Reparatur von Heizungsanlagen wie Gas-, Elektro- und Holzkesseln.
→ Mein Service umfasst / die Installation, / Wartung und Reparatur / von Heizungsanlagen / wie Gas-, Elektro- und Holzkesseln.

**[iter4-s4-komplettservice]** 22 слов · было блоков: 4
Das Besondere an meinem Angebot ist der Komplettservice aus einer Hand, von der Planung und Neuinstallation bis zur regelmäßigen Wartung und Notfallreparatur.
→ Das Besondere an meinem Angebot ist / der Komplettservice / aus einer Hand, / von der Planung / und Neuinstallation / bis zur regelmäßigen Wartung / und Notfallreparatur.

**[iter4-s5-zielgruppe-cop]** 6 слов · было блоков: 2
Meine Zielgruppe sind Privatkunden und Hausverwaltungen.
→ Meine Zielgruppe sind / Privatkunden und Hausverwaltungen.

**[iter4-s6-dass-weil]** 18 слов · было блоков: 5
Ich denke, dass diese Idee sehr gute Chancen auf dem Markt hat, weil kompetente Handwerker immer gefragt sind.
→ Ich denke, / dass diese Idee / sehr gute Chancen / auf dem Markt hat, / weil kompetente Handwerker / immer gefragt sind.

## итерация 4b — однородные члены без союза — 2 шт.

**[iter4b-s3-asyndeton]** 15 слов · было блоков: 3
Mein Service umfasst die Installation, Wartung und Reparatur von Heizungsanlagen wie Gas-, Elektro- und Holzkesseln.
→ Mein Service umfasst / die Installation, / Wartung und Reparatur / von Heizungsanlagen / wie Gas-, Elektro- und Holzkesseln.

**[iter4b-s6-weil-block]** 18 слов · было блоков: 4
Ich denke, dass diese Idee sehr gute Chancen auf dem Markt hat, weil kompetente Handwerker immer gefragt sind.
→ Ich denke, / dass diese Idee / sehr gute Chancen / auf dem Markt hat, / weil kompetente Handwerker / immer gefragt sind.

## итерация 5 — генитив, относительное, PROPN/ADV — 5 шт.

**[iter5-s3-relativ]** 11 слов · было блоков: 3
Das ist ein Unternehmen, das Tresore und Sicherheitslösungen für Banken produziert.
→ Das ist ein Unternehmen, / das Tresore / und Sicherheitslösungen / für Banken produziert.

**[iter5-s9-genitiv]** 8 слов · было блоков: 2
Später habe ich als Leiter des Konstruktionsbüros gearbeitet.
→ Später habe ich / als Leiter / des Konstruktionsbüros gearbeitet.

**[iter5-s12-direktor]** 9 слов · было блоков: 2
Schließlich habe ich die Position des Technischen Direktors übernommen.
→ Schließlich habe ich / die Position / des Technischen Direktors übernommen.

**[iter5-s13-conj-det]** 19 слов · было блоков: 4
In dieser Rolle war ich für die gesamte technische Strategie, die Optimierung der Produktionsprozesse und die strategische Planung verantwortlich.
→ In dieser Rolle war ich / für die gesamte technische Strategie, / die Optimierung der Produktionsprozesse / und die strategische Planung verantwortlich.

**[iter5-s5-propn-adv]** 19 слов · было блоков: 5
Das Unternehmen hat Standorte in der Ukraine sowie in Polen und exportiert seine Produkte in mehr als fünfundfünfzig Länder.
→ Das Unternehmen hat Standorte / in der Ukraine / sowie in Polen / und exportiert seine Produkte / in mehr als fünfundfünfzig Länder.

## итерация 5b — «bei der Firma» — 1 шт.

**[iter5b-s2-bei-der-firma]** 7 слов · было блоков: 2
Ich habe bei der Firma „Paritet-K“ gearbeitet.
→ Ich habe / bei der Firma „Paritet-K“ gearbeitet.

## итерация 6 — блоки из 2 слов — 10 шт.

**[iter6-min2-fuer-mich-ist]** 8 слов · было блоков: 3
Für mich ist eine gute Arbeitsatmosphäre sehr wichtig.
→ Für mich ist / eine gute Arbeitsatmosphäre / sehr wichtig.

**[iter6-min2-taegliche-motivation]** 5 слов · было блоков: 2
Sie gibt mir tägliche Motivation.
→ Sie gibt mir / tägliche Motivation.

**[iter6-min2-erstens-ist]** 4 слов · было блоков: 2
Erstens ist Jobsicherheit wichtig.
→ Erstens ist / Jobsicherheit wichtig.

**[iter6-min2-gibt-vertrauen]** 5 слов · было блоков: 2
Ein stabiler Job gibt Vertrauen.
→ Ein stabiler Job / gibt Vertrauen.

**[iter6-min2-drittens-ist]** 6 слов · было блоков: 2
Drittens ist eine offene Kommunikation wichtig.
→ Drittens ist / eine offene Kommunikation wichtig.

**[iter6-min2-gute-kollegen]** 5 слов · было блоков: 2
Gute Kollegen unterstützen sich gegenseitig.
→ Gute Kollegen / unterstützen sich gegenseitig.

**[iter6-min2-arbeitsklima-muss]** 5 слов · было блоков: 2
Das Arbeitsklima muss respektvoll sein.
→ Das Arbeitsklima muss / respektvoll sein.

**[iter6-min2-gute-kommunikation-war]** 6 слов · было блоков: 2
Gute Kommunikation war mir sehr wichtig.
→ Gute Kommunikation war / mir sehr wichtig.

**[iter6-min2-selbststaendiger-klimaanlagen]** 9 слов · было блоков: 3
Nach der Arbeit habe ich als Selbstständiger Klimaanlagen installiert.
→ Nach der Arbeit habe ich / als Selbstständiger / Klimaanlagen installiert.

**[iter6-min2-heizungsanlagen-eingebaut]** 6 слов · было блоков: 2
Im Winter habe ich Heizungsanlagen eingebaut.
→ Im Winter habe ich / Heizungsanlagen eingebaut.

## итерация 7 — прилагательное, запятая, переразбивка — 8 шт.

**[iter7-c12-als-technischer]** 6 слов · было блоков: 2
Ich habe als Technischer Direktor gearbeitet.
→ Ich habe / als Technischer Direktor gearbeitet.

**[iter7-c12-neue-dinge]** 9 слов · было блоков: 3
Wenn man neue Dinge lernen kann, bleibt man motiviert.
→ Wenn man / neue Dinge lernen kann, / bleibt man motiviert.

**[iter7-c12-wichtigen-menschen]** 9 слов · было блоков: 3
Ich möchte von einem für mich wichtigen Menschen erzählen.
→ Ich möchte / von einem für mich / wichtigen Menschen erzählen.

**[iter7-c13-moeglichkeit-sich]** 13 слов · было блоков: 4
Die Möglichkeit, sich weiterzuentwickeln, ist wichtig, zum Beispiel durch Kurse oder neue Aufgaben.
→ Die Möglichkeit, / sich weiterzuentwickeln, / ist wichtig, / zum Beispiel durch Kurse / oder neue Aufgaben.

**[iter7-c13-gelernt-bin]** 13 слов · было блоков: 3
Mein Vater war Schweißer und ich habe auch Schweißer gelernt, bin aber Schweißingenieur.
→ Mein Vater war Schweißer / und ich habe auch / Schweißer gelernt, / bin aber Schweißingenieur.

**[iter7-c13-getan-was]** 11 слов · было блоков: 3
Aber mein Vater hat alles für uns getan, was er konnte.
→Aber mein Vater hat / alles für uns getan, / was er konnte.

**[iter7-c13-ich-glaube-er]** 9 слов · было блоков: 3
Ich glaube, er hätte mir noch viel zeigen können.
→ Ich glaube, / er hätte mir / noch viel zeigen können.

**[iter7-seg2-erhat-meine-einstellung]** 8 слов · было блоков: 3
Er hat meine Einstellung zur Arbeit stark beeinflusst.
→ Er hat / meine Einstellung zur Arbeit / stark beeinflusst.

## итерация 8 — пакет про работу в Украине — 17 шт.

**[iter8-s1-arbeitsuche-ukraine]** 9 слов · было блоков: 3
Ich möchte über die Arbeitssuche in der Ukraine erzählen.
→ Ich möchte / über die Arbeitssuche / in der Ukraine erzählen.

**[iter8-s2-online]** 6 слов · было блоков: 2
Heute macht man fast alles online.
→ Heute macht man / fast alles online.

**[iter8-s3-jobportale]** 14 слов · было блоков: 4
Die meisten Jobs findet man auf Jobportalen wie Work.ua oder Rabota.ua und auf LinkedIn.
→ Die meisten Jobs / findet man / auf Jobportalen / wie Work.ua oder Rabota.ua / und auf LinkedIn.

**[iter8-s4-tipps]** 7 слов · было блоков: 2
Tipps von Freunden sind auch sehr wichtig.
→ Tipps von Freunden sind / auch sehr wichtig.

**[iter8-s5-agenturen]** 8 слов · было блоков: 3
Es gibt auch private Agenturen für die Arbeitssuche.
→ Es gibt auch / private Agenturen / für die Arbeitssuche.

**[iter8-s6-kontakt]** 6 слов · было блоков: 2
Der erste Kontakt ist meistens online.
→ Der erste Kontakt ist / meistens online.

**[iter8-s7-lebenslauf]** 10 слов · было блоков: 3
Man schickt den Lebenslauf über ein Portal oder per E-Mail.
→ Man schickt den Lebenslauf / über ein Portal / oder per E-Mail.

**[iter8-s8-anschreiben]** 18 слов · было блоков: 4
Im Gegensatz zu Deutschland ist ein Anschreiben in der Ukraine oft sehr kurz oder wird gar nicht benötigt.
→ Im Gegensatz zu Deutschland ist / ein Anschreiben / in der Ukraine / oft sehr kurz / oder wird gar nicht benötigt.

**[iter8-s9-lebenslauf-wichtigst]** 7 слов · было блоков: 2
Das Wichtigste ist ein gut geschriebener Lebenslauf.
→ Das Wichtigste ist / ein gut geschriebener Lebenslauf.

**[iter8-s10-schritte]** 11 слов · было блоков: 3
Der Bewerbungsprozess besteht / in der Regel / aus zwei bis drei Schritten.
→

**[iter8-s11-erstgespraech]** 10 слов · было блоков: 3
Zuerst gibt es / ein kurzes Erstgespräch / mit einem Personalleiter (Personalmanager).
→

**[iter8-s12-vorstellungsgespraech]** 8 слов · было блоков: 3
Danach folgt / ein fachliches Vorstellungsgespräch / mit dem Abteilungsleiter.
→

**[iter8-s13-testaufgabe]** 15 слов · было блоков: 3
Anders als in Deutschland / ist es oft auch notwendig, / eine kleine Testaufgabe / zu erledigen (lösen).
→

**[iter8-s14a-sagen]** 4 слов · было блоков: 1
Zusammenfassend möchte ich sagen:
→

**[iter8-s14b-jobsuche]** 11 слов · было блоков: 2
Die Jobsuche in der Ukraine ist / ein schneller und moderner Prozess.
→

**[iter8-s15-chancen]** 15 слов · было блоков: 4
Diejenigen, die Flexibilität zeigen / und über entsprechende Erfahrung verfügen, / haben gute Chancen / auf dem Arbeitsmarkt.
→

**[iter8-s16-aussichten]** 15 слов · было блоков: 4
Wer flexibel ist / und die passende Erfahrung mitbringt, / hat auf dem Arbeitsmarkt / sehr gute Aussichten.
→
