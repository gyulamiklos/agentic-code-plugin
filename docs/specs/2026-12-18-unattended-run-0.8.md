# Felügyelet nélküli futás és számozott skillnevek (0.8.0)

## Cél
1. Új skill, `04-unattended-run`: megtervez és előkészít egy akár 10 órás, felügyelet nélküli futást (feladatsor, friss munkamenet feladatonként, token nélküli elosztó), úgy, hogy a kontextus ne teljen be, a keretlimit ne égesse el a sort, és az ágens akkor se vágjon le sarkokat, ha senki nem nézi.
2. Minden skill nevének eleje sorszám, a gyakrabban kézzel hívottak elöl.
3. A több előfizetéses fiók közötti automatikus váltás: **nem épül**; indoklás és a hivatalos utak a skillben.

Alap: egy valódi éjszakai kísérlet 12 tanulsága és a webes kutatás (helyben: `research/2026-12-18-unattended-runs.md`).

Gyula döntései (2026-12-18): név `unattended-run`; sorrend gyakoriság szerint, a magától betöltődők a végén; limitnél csak vár a resetig (nincs API-kulcsos folytatás); alapból auto mód (`--permission-mode auto --permission-prompts none`).

## Számozás
01-resume-work, 02-save-work, 03-spec, 04-unattended-run, 05-orchestrate, 06-project-setup, 07-improve-workflow, 08-tidy-notes, 09-design, 10-design-review, 11-seo, 12-security-check, 13-privacy-check, 14-working-mode, 15-quality-gate, 16-match-the-codebase, 17-git-workflow, 18-commit-writing.
Törő változás: a régi `/agentic-code:<név>` hívások megszűnnek. A pluginon belül minden hivatkozás átíródik (skillek, ügynökök, sablonok, README, tesztek). A régi specek és a `decisions.md` történeti szöveg, nem íródnak át.

## Az elosztó (`skills/04-unattended-run/templates/run.py`)
python3 standard könyvtár, macOS és Linux. A projektbe másolva: `unattended/run.py`, mellette `config.json`, `PREAMBLE.md`, `tasks/`, `briefs/`, `partial/`, `state/`, `log/`, `STATUS.md`.
- [x] Alparancsok: `run` (egy menet: amíg van futtatható feladat), `loop` (ismétel, a resetig alszik), `plan` (mit futtatna, milyen sorrendben, claude nélkül), `self-test` (limitminta és reset-idő a mintaszövegeken, a `claude` és a flagek megléte), `pause`, `resume`, `approve <id>`, `status`.
- [x] Zár (`fcntl.flock`), `state/pause`, `state/resume-after` (ISO idő): előtte `claude` nem indul.
- [x] Feladat-fejléc (`---` blokk): `needs: 03 04`, `review: true`. Futtatható: nincs kész/bukott, minden `needs` kész, és `review`-nál van `state/<id>.approved`. A bukott előfeltételű feladat `blocked`.
- [x] Kész csak a `state/<id>.done` jelzővel; a kilépési kód nem számít.
- [x] Limit: tág minta (`hit your .*limit`, `usage limit`, `limit reached`, `rate.?limit`, `resets? (at )?[0-9]`, `overloaded`, `529`) a kimenet végén és a JSON `result`-ban; nem számít próbának; a reset időpontja (`3:50am (Europe/Budapest)`, `11pm`) a `resume-after`-be, +2 perc; ha nem olvasható, most + 30 perc.
- [x] Egyéb hiba: próbaszám, `max_attempts` (3) után `.failed`.
- [x] Időkorlát feladatonként (`task_timeout_min`, 60): SIGINT, 60 s múlva kill.
- [x] Környezet: `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`.
- [x] Ág-őr: ha a `config.branch` nem egyezik az aktuális ággal, vagy az ág az alapértelmezett, nem indul.
- [x] `STATUS.md` minden lépés után, token nélkül: fiók (`claude auth status`), feladatonként állapot, próbák, a napló utolsó sora; következő próba ideje; a szünet és az újraindítás parancsa.
- [x] Vége: `state/finished`, opcionális `on_finish` parancs (alapból üres; pl. leállítás).

## A skill
- [x] Mikor éri meg, mikor nem (feltáró vagy ízlésfüggő munka, spec nélkül nem).
- [x] Tervezés: cél, időablak, keretbecslés (egy 5 órás ablak kb. 2–3 nehéz feladat; az első éjszaka kalibrál), feladatok ≤ 30–40 perc, függőségek, jóváhagyási pontok, fontossági sorrend, „Done when” ellenőrizhetően.
- [x] Biztonság: auto mód, izoláció javasolt (konténer / `srt`), saját ág, push soha, a `.claude/`, hookok, `.mcp.json` és az elosztó nem szerkeszthető (az elosztó csak külön, kiemelt commitban); a preambulum kimondja, hogy rögzített és ember nézi át, és megnevezi a csalásokat (Truthgate).
- [x] Indítás előtti ellenőrzőlista: `self-test`, `plan`, fiók, branch, szünet és újraindítás parancsa a STATE-ben.
- [x] Reggel: STATUS, jegyzetek, független `reviewer` a diffre a „Done when” ellen, éjszakai döntések jóváhagyása.
- [x] Fiókváltás: miért nem (AUP, „ordinary, individual usage”), mi van helyette (resume-after, nagyobb csomag, usage credits, API-kulcs).

## Kiadás
- [x] `plugin.json` 0.8.0, leírás; README táblázat és „What's new”; `project-setup` sablonjai az új nevekkel.
- [x] `tests/test_unattended_run.py` hamis `claude`-dal: kész, limit (nem számít, resume-after, a következő menet kilép), bukás 3 után, függőség, jóváhagyás, szünet, ág-őr, reset-idő.

## Végső ellenőrzés
`scripts/check.sh` zöld; `claude plugin validate plugins/agentic-code` zöld; `git grep` nem talál régi skillnevet `agentic-code:` után; egy kézi `run.py plan` és `self-test` egy ideiglenes repóban.
