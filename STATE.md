# Állapot

Frissítve: 2026-12-28. Egy oldal maradjon: a `b-save-work` írja át, az `a-resume-work` olvassa először.

## Mi ez
Az `agentic-code` többplatformos (Claude Code + Antigravity) plugin forrása (skillek, ügynökök, guard hook, `f-project-setup` sablonok).

## Most
- **0.12.0 a `feat/planning-gate` ágon, helyben, push és PR nélkül:** tervezési kapu (`c-spec`), `d-unattended-run quick`, döntéslista a `STATUS.md`-ben, párhuzamos szálak (`q-git-workflow` 9.), méretkorlát a mentésnél. Spec: `docs/specs/2026-12-28-planning-gate-and-quick-run.md`. Kipróbálva mintaprojektben, Claude Code-dal; Antigravityben még nem. A projektekbe korábban bemásolt `run.py` és `PREAMBLE.md` fájlokat cserélni kell.
- **0.11.1:** az első éles `agy`-s futás tanulságai: valódi útvonal szimlink helyett, a megtagadott művelet felismerése, `run.py start`, `start.sh` sandbox-sablon, platformonkénti ügynökfájlok (`agents/`, `claude-agents/`). Három hosszú futás hibátlanul lement vele (29 feladat); a korábban bemásolt `run.py` és `start.sh` fájlokat a projektekben cserélni kell.
- **0.11.0:** a párhuzamos felügyelet nélküli futások közös, gépi keret-állapotból választanak előfizetést (`run.py usage`). Spec: `docs/specs/2026-12-24-unattended-shared-usage.md`. Két valódi CLI-s párhuzamos futás még nem volt.
- **0.10.0:** a `d-unattended-run` limitnél másik szolgáltató előfizetésén folytatja (`runners`: Claude Code, majd Antigravity Claude- és Gemini-modellel). Spec: `docs/specs/2026-12-24-unattended-runner-fallback.md`. Valóban kimerült `agy`-keretet még nem láttunk, csak szimulált teszt fedi.
- **0.9.0 beolvasztva** (#14): többplatformos kompatibilitás (Claude Code + Antigravity). Spec: `docs/specs/2026-12-19-multi-agent-compatibility-0.9.md`.
- README átrendezve: telepítés és használat elöl, „What's new” csak az utolsó hét, rövid sorokkal (szabály a `CLAUDE.md` Kiadás részében). A repó nyilvános, `gyulamiklos/agentic-code-plugin`.
- Elutasítva vagy elhalasztva (2026-11-08): ASD-STE100 átírás, „zero-terminal” mód, külön `ephemeral-run` skill; az „LLM wiki” a 0.6.0 mérése utánig.

## Blokkol / várunk rá
- Gyula: az eszközökön `/plugin marketplace update agentic-code-plugin`.

## Következő lépés
- A 0.12.0 pusholása és PR-ja (Gyula engedélye kell hozzá).
- A 0.12.0 mérése 2027-01-25-én vagy három nagy feature után: a mérőszámok a specben.
- Ágensek összehasonlítása saját, valódi feladatokon (hiba, felület, refaktor, átnézés): még nincs terv.
0. Az első valódi, több futtatós éjszakai futás után: megnézni a naplóban, mit ír az `agy` kimerült keretnél, és felvenni a `LIMIT_SAMPLES`-be.
1. Az `orchestrate` mérése egy valódi, nagyobb specen (darabonként több fájl), interaktív módban. A meglévő projektek `scripts/check.sh`-ja a régi sablonból van: a `project-setup existing` frissítse (a worktree-ből útvonallal hívva különben a vezénylő checkoutját nézi).
2. A `motion-workshop` oldalán: a `dev-recap` olvassa a „What's new” sorokat és a `notes/` döntéseit; a `motion-film` a `DESIGN.md`-t, ha nincs márkacsomag (ott készül, nem itt).
3. A 0.6.0 kipróbálása egy valódi többfős projekten; `notes.py health --save` kiindulás, négy hét múlva összevetés.
4. Régebbi nyitott tételek: a 0.5.0 küszöbeinek mérése; a TDAD és az ImpossibleBench elsődleges forrásai.

## Súrlódás
- A `scripts/check.sh` kb. 35 s, minden commitnál lefut. Ha zavaró lesz: a lassú tesztek külön címkére.
- A hook alatt a `git commit` exportálja a `GIT_*` változókat; az ideiglenes git-repós tesztek importkor törlik őket. Új ilyen teszt ugyanígy tegye.
- Fej nélküli A/B futás: a `bypassPermissions` mód a helyi auto módban tiltott; `acceptEdits` + `--allowedTools` működik. Az al-ügynök shellje minden hívás után visszaáll; a láncolt parancsok elakadnak.
