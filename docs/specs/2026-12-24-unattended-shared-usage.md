# Párhuzamos felügyelet nélküli futások: közös keret-állapot

Állapot: megvalósítva. Alap: `docs/specs/2026-12-24-unattended-runner-fallback.md` (0.10.0, `runners`).

## Cél
Ha a felhasználó egyszerre több felügyelet nélküli futást indít (külön projektben vagy külön worktree-ben), ne ugyanazt az előfizetést fogyasszák, amíg van szabad másik. Az elosztók (`run.py`) egy közös, gépi állapotból olvassák ki, min indítsák a következő feladatot. Az ágensek nem beszélgetnek egymással, az egyeztetés nem kerül tokenbe. Ha nem fut semmi, az állapot üres.

## Fogalmak
- **Keret:** amiből a futtató fogyaszt. Három van: `claude`, `agy:gemini`, `agy:3p` (az `agy` Claude- és GPT-modelljei). A futtató `cli` és `model` mezőjéből adódik, nem kell beállítani. Két futás futtatóinak a neve eltérhet, a keretük akkor is közös.
- **Élő futás:** `run` vagy `loop`, amelynek a folyamata fut, akkor is, ha épp resetre vár.

## Viselkedés

### Választás
- [x] Minden feladat előtt az elosztó a saját `runners` listájából választ, ebben a sorrendben:
  1. kiesik, ami limiten van vagy félre van téve;
  2. a maradékból az első, amelynek a keretét más élő futás épp nem használja;
  3. ha mindet használja más, akkor az, amelyiket a legkevesebb futás használja; egyenlőségnél a listában előrébb álló. Szabad keret mellett tehát egy futás sem vár a másikra.
- [x] A választás és a foglalás egy zár alatt történik: két egyszerre induló futás nem választhatja ugyanazt, ha van másik szabad.
- [x] A foglalás egy feladatra szól. A feladat végén megszűnik, és a következőnél újra a lista eleje az első jelölt.
- [x] Egyetlen futásnál, illetve `runners` nélkül a választás ugyanaz, mint a 0.10.0-ban. A `runners` nélküli futás is bejegyzi magát, hogy a többi kikerülje.

Példa: mindkét futás listája `claude`, `agy-claude`, `agy-gemini`.

| Helyzet | A futás | B futás |
|---|---|---|
| indulás | `claude` | `agy-claude` |
| a `claude` limiten | `agy-gemini` | `agy-claude` |
| az `agy:3p` is limiten | `agy-gemini` | `agy-gemini` (közösen) |
| a `claude` resetje után | a következő feladatot kezdő futás kapja a `claude`-ot | a másik marad az `agy-gemini`-n |

### Limit megosztása
- [x] Ha egy futás limitbe ütközik, és a reset ideje ismert, a többi futás a resetig nem indít ezen a kereten.
- [x] Ismeretlen reset, túlterhelés (529) és hibás futtató (kijelentkezés, hiányzó bináris) csak a saját futásban számít, mint eddig.
- [x] A `claude` limitje csak az ugyanazzal a `model` értékkel futó futtatókra vonatkozik, mert a limit modellhez is kötődhet. Az `agy`-nál a teljes modellcsoportra vonatkozik.

### Visszaállítás alapállapotra
Alapállapot: nincs futás, nincs foglalás, nincs limit bejegyezve.
- [x] **Feladat vége** (kész, bukott, limit, időtúllépés): a foglalás megszűnik.
- [x] **Futás vége** bármilyen okból (kész, szünet, jóváhagyásra vár, hibás beállítás, kivétel): a futás bejegyzése törlődik. A többi élő futás adatai és a limitek maradnak.
- [x] **Az utolsó élő futás vége:** a limitek is törlődnek, nem marad futás- és limitbejegyzés (a `lock` fájl és az üres `runs/` igen).
- [x] **Összeomlás, `kill -9`, áramszünet:** a halott futás bejegyzését a következő olvasó felismeri és törli. Ha nem maradt élő futás, a limiteket is.
- [x] **Kész sor:** a projekt saját `state/resume-after*` fájljai is törlődnek. A `.done`, `.failed` és `.attempts` jelzők és a napló maradnak, mert azok a futás eredményei.
- [x] Lejárt limit nem számít, és olvasáskor törlődik.
- [x] A `resume` parancs a saját futtatók kereteinek közös limitjét is törli.

### Felület
- [x] `python3 unattended/run.py usage`: keretenként szabad-e vagy meddig van limiten, melyik futás melyik feladattal használja, és **ez a futás most min indítana**. Tokenbe nem kerül, nem foglal.
- [x] `python3 unattended/run.py usage reset`: kézi visszaállítás. Törli a limiteket és a halott futásokat; élő futás bejegyzését nem törli, hanem kiírja.
- [x] A `STATUS.md` „Runners” sora jelzi, ha egy keretet más futás használ.

### Hibatűrés
- [x] Ha a közös mappa nem írható vagy sérült, a futás figyelmeztetéssel, a 0.10.0 szerint megy tovább. A közös állapot hibája sosem állít meg futást, és nem számít próbának.

## Nem része
- Üzenőfal vagy bármilyen ágensek közötti üzenet.
- Az interaktív munkamenetek fogyasztásának figyelése; váltás a limit előtt, a maradék keret alapján.
- Zárak más közös erőforrásra (port, szimulátor), fájlütközések figyelése futások között.
- Több gép közötti egyeztetés. Konténerben futó elosztó csak akkor vesz részt, ha a mappa fel van csatolva.

## Terv
**Hely:** `$XDG_STATE_HOME/agentic-code/usage/`, alapból `~/.local/state/agentic-code/usage/`, `0700` joggal. Projekten kívül van, így gitbe nem kerülhet. Fiókadat nem kerül bele, csak helyi útvonal, ág és feladatazonosító.

| Fájl | Tartalom |
|---|---|
| `lock` | rövid `flock` minden olvasás-módosítás-írás köré; munkamenet futása alatt nincs tartva |
| `runs/<id>.json` | `{"dir", "branch", "task", "pool", "since"}`; a `task` és a `pool` üres, ha a futás vár. Az `<id>` a munkamappa útvonalának rövid hash-e |
| `limits.json` | `{"<keret>[@<claude-modell>]": "<ISO idő>"}` |

**Élő-e egy futás:** az elosztó a saját `runs/<id>.json` fájlján végig `flock`-ot tart. Aki meg tudja szerezni ezt a zárat, az halott futást talált, és törli. A zárat az operációs rendszer a folyamat bármilyen halálakor elengedi, ezért nem kell PID-et vagy szívverést figyelni. A Python a fájlleírót nem örökíti a gyerekfolyamatra, így egy ott ragadt munkamenet sem tartja életben.

**Kód** (`templates/run.py`, a mostani minták szerint, standard könyvtárral, macOS-en is):
- `pool(runner)`: az `agy_quota` csoportválasztását is ez adja, hogy egy helyen legyen;
- `shared()`: kontextuskezelő a közös zárra; hibánál `None`, és a hívó a helyi állapottal megy tovább;
- `pick_runner(cfg, tid)`: a választás és a foglalás; az `one_pass` mostani „első szabad” sorát váltja;
- `aside_until(runner)`: a helyi és a közös határidő közül a későbbi; így a `resume_after`, a `loop` alvása és a `STATUS.md` változatlanul működik;
- `limit_reset`: visszaadja azt is, hogy a reset ismert vagy becsült;
- `cmd_run` és `cmd_loop`: bejegyzés az elején, törlés `finally`-ben.

**Dokumentáció:** a `SKILL.md` 8. szakaszába a párhuzamos futás: futásonként külön worktree és ág, a `usage` parancs, és hogy a listára csak olyan futtató kerüljön, amelyiken a feladatok elfogadhatók, mert párhuzamos futásnál a hátrébb állók gyakrabban kapnak munkát. A már bemásolt régi `run.py` nem vesz részt az egyeztetésben, frissíteni kell.

## Feladatok
1. [x] Közös állapot: bejegyzés, élő/halott felismerés, visszaállítás. Teszt: rendes vég, kivétel, `kill -9` után üres; két élő futásnál az egyik vége nem törli a másikét és a limiteket.
2. [x] Választás és foglalás. Teszt: a fenti táblázat sorai; két egyszerre induló futás eltérő keretet kap; egy futásnál a 0.10.0 sorrendje.
3. [x] Limit megosztása. Teszt: ismert reset átmegy, ismeretlen nem; más `model` értékű `claude` futtató nem áll meg; `resume` töröl.
4. [x] `usage`, `usage reset`, `STATUS.md`. Teszt: a kiírt választás megegyezik azzal, amin a feladat ténylegesen indul.
5. [x] Hibatűrés. Teszt: nem írható mappa, sérült `limits.json`.
6. [x] `SKILL.md`, `why.md`, README, `docs/decisions.md`.

A tesztek saját `XDG_STATE_HOME`-ot kapnak, a valódi állapothoz nem nyúlnak.

## Ellenőrzés
`scripts/check.sh` zöld. Egy próba két eldobható repóval és hamis CLI-kkel: a két `loop` egyszerre fut, a `usage` közben két külön keretet mutat, az egyik `kill -9`-et kap, a másik végigmegy, a végén a közös mappa üres.
