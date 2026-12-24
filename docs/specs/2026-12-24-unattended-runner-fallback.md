# Felügyelet nélküli futás: platformváltás limitnél

## Cél
Ha a felhasználónak több, különböző szolgáltatónál van előfizetése, a `d-unattended-run` elosztója limitnél ne álljon le a resetig, hanem a következő futtatón folytassa a sort. Első párosítás: Claude Code + Antigravity CLI (`agy`), amelynél a Claude- és a Gemini-modellek kerete külön fogy.

## Viselkedés
- [x] `config.json` → `runners`: sorrendezett lista (`name`, `cli`: `claude` vagy `agy`, `model`, opcionálisan `bin`, `permission_mode`, `extra_args`). Nélküle minden úgy működik, mint eddig.
- [x] Minden feladat az első olyan futtatón indul, amelyik nincs limiten. A reset után magától visszatér az előrébb állóhoz.
- [x] Limit közben: a futtató a saját resetjéig kimarad (`state/resume-after.<név>`), ugyanaz a feladat azonnal a következőn folytatódik, próbának nem számít. Csak akkor vár, ha mindegyik limiten van: a legkorábbi resetig.
- [x] `agy` limitje: az `agy usage --json` modellcsoportja (`gemini-*`, minden más modellnél `3p-*`) dönt, és a reset ideje is onnan jön; a hibaszöveg csak tartalék.
- [x] Több futtatónál az egy percen belül hibával leálló vagy el sem induló futtató (kijelentkezés, hiányzó bináris) `limit_wait_min` percre kimarad, figyelmeztetéssel, próba nélkül. Feladatonként korlátozott számú halasztás után a hiba próbának számít, hogy egy rossz feladat ne tartsa fel a sort.
- [x] `STATUS.md`: futtatónként szabad-e vagy meddig vár, és feladatonként melyik futtatón ment utoljára.
- [x] `self-test` és `plan` minden futtatót ellenőriz, illetve kiír (`agy`: kapcsolók, a modell létezik, a keret lekérdezhető).
- [x] A preambulum szerint a következő munkamenet más modell is lehet: a félbehagyott munkát folytatja.

## Nem része
- Több fiók ugyanannál a szolgáltatónál (a 8. szakasz tiltása marad).
- Más CLI-k (Codex, Gemini CLI); feladatonkénti futtató-megkötés; váltás limit előtt, a keret alapján.

## Ellenőrzés
`tests/test_unattended_run.py` hamis `claude`-dal és `agy`-vel; `scripts/check.sh`; egy valódi menet eldobható repóban, ahol a hamis `claude` limitet jelez, és a valódi `agy` fejezi be a feladatot.
