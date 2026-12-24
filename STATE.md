# Állapot

Frissítve: 2026-12-24. Egy oldal maradjon: a `b-save-work` írja át, az `a-resume-work` olvassa először.

## Mi ez
Az `agentic-code` többplatformos (Claude Code + Antigravity) plugin forrása (skillek, ügynökök, guard hook, `f-project-setup` sablonok).

## Most
- **0.11.1:** az első éles `agy`-s futás tanulságai: valódi útvonal szimlink helyett, a megtagadott művelet felismerése, `run.py start`, `start.sh` sandbox-sablon, platformonkénti ügynökfájlok (`agents/`, `claude-agents/`). Hosszú futás ezzel a változattal még nem volt; a korábban bemásolt `run.py` és `start.sh` fájlokat a projektekben cserélni kell.
- **0.11.0:** a párhuzamos felügyelet nélküli futások közös, gépi keret-állapotból választanak előfizetést (`run.py usage`). Spec: `docs/specs/2026-12-24-unattended-shared-usage.md`. Két valódi CLI-s párhuzamos futás még nem volt.
- **0.10.0:** a `d-unattended-run` limitnél másik szolgáltató előfizetésén folytatja (`runners`: Claude Code, majd Antigravity Claude- és Gemini-modellel). Spec: `docs/specs/2026-12-24-unattended-runner-fallback.md`. Valóban kimerült `agy`-keretet még nem láttunk, csak szimulált teszt fedi.
- **0.9.0 beolvasztva** (#14): többplatformos kompatibilitás (Claude Code + Antigravity). Spec: `docs/specs/2026-12-19-multi-agent-compatibility-0.9.md`.
- **0.6.1 beolvasztva** (#9): modell a feladathoz, képes bemenet a `spec`-ben és a `design`-ban, eldobható szkriptek.
- **0.7.0 beolvasztva** (#10): `orchestrate` skill, `agents/implementer.md` (Sonnet) és `reviewer.md` (fő modell), A/B „single vs orchestrated” az `improve-workflow`-ban. Spec: `docs/specs/2026-11-08-orchestrate-0.7.md`; friss al-ügynökös átnézés megvolt (8 találat, javítva); első A/B mérés a `docs/decisions.md` legfelső bejegyzésében.
- README átrendezve: telepítés és használat elöl, „What's new” csak az utolsó hét, rövid sorokkal (szabály a `CLAUDE.md` Kiadás részében). A repó nyilvános, `gyulamiklos/agentic-code-plugin`.
- Elutasítva vagy elhalasztva (2026-11-08): ASD-STE100 átírás, „zero-terminal” mód, külön `ephemeral-run` skill; az „LLM wiki” a 0.6.0 mérése utánig.

## Blokkol / várunk rá
- Gyula: az eszközökön `/plugin marketplace update agentic-code-plugin`.

## Következő lépés
0. Az első valódi, több futtatós éjszakai futás után: megnézni a naplóban, mit ír az `agy` kimerült keretnél, és felvenni a `LIMIT_SAMPLES`-be.
1. Az `orchestrate` mérése egy valódi, nagyobb specen (darabonként több fájl), interaktív módban. A meglévő projektek `scripts/check.sh`-ja a régi sablonból van: a `project-setup existing` frissítse (a worktree-ből útvonallal hívva különben a vezénylő checkoutját nézi).
2. A `motion-workshop` oldalán: a `dev-recap` olvassa a „What's new” sorokat és a `notes/` döntéseit; a `motion-film` a `DESIGN.md`-t, ha nincs márkacsomag (ott készül, nem itt).
3. A 0.6.0 kipróbálása egy valódi többfős projekten; `notes.py health --save` kiindulás, négy hét múlva összevetés.
4. Régebbi nyitott tételek: a 0.5.0 küszöbeinek mérése; a TDAD és az ImpossibleBench elsődleges forrásai.

## Súrlódás
- A `scripts/check.sh` kb. 35 s, minden commitnál lefut. Ha zavaró lesz: a lassú tesztek külön címkére.
- A hook alatt a `git commit` exportálja a `GIT_*` változókat; az ideiglenes git-repós tesztek importkor törlik őket. Új ilyen teszt ugyanígy tegye.
- Fej nélküli A/B futás: a `bypassPermissions` mód a helyi auto módban tiltott; `acceptEdits` + `--allowedTools` működik. Az al-ügynök shellje minden hívás után visszaáll; a láncolt parancsok elakadnak.
