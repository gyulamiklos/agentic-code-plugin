# Többplatformos kompatibilitás: Claude Code + Antigravity + Gemini (0.9.0)

## Cél
Az `agentic-code` plugin jelenleg Claude Code-ra van kihegyezve (`.claude-plugin/plugin.json`, `Bash` hook-séma, `model: sonnet`, számjegyes skill-nevek, `CLAUDE.md`-központú sablonok). Emiatt Antigravity-ben:
- a 18 skillből csak 1 (`18-commit-writing`) tölt be, mert a számjeggyel kezdődő mappanevek (`01-`..`18-`) egymásra ütköznek az Antigravity betöltőjében;
- a 2 subagent (`implementer`, `reviewer`) frontmatter-hiba miatt 0-val töltődik be;
- a `guard.py` hook elindul ugyan, de Claude-sémát olvas (`tool_input.command`), ezért Antigravity alatt csendben fail-open módon semmit nem véd;
- a plugin csak Claude-ból konvertálva telepíthető, nem natívan.

A cél, hogy **egyetlen közös plugin-mappa (`plugins/agentic-code/`)** natívan betöltődjön és teljes értékűen működjön Claude Code-ban és Antigravity-ben is (és a projekt-utasítások Gemini CLI-vel / Cursorral / Codex-szel is kompatibilisek legyenek).

Gyula döntései (2026-12-19):
1. **`AGENTS.md` az alap (Single Source of Truth)** többplatformos projekteknél, a `CLAUDE.md` erre hivatkozik (`@AGENTS.md`). A `project-setup` interjúban kérdezze meg, milyen agenteket tervez a felhasználó használni, és csak a szükséges fájlokat hozza létre.
2. **Betűjeles előtag (`a-`..`r-`)** a számjegyek (`01-`..`18-`) helyett, hogy a fontossági sorrend megmaradjon, de Antigravity-ben minden skill betöltsön.
3. **Többplatformos `guard.py` hook**, amely Claude Code és Antigravity bemenetet/kimenetet is kezel.
4. **Natív Antigravity import / betöltés** támogatása (ne kelljen Claude-ból átmásolni/konvertálni).

---

## 1. Natív többplatformos csomagolás (`plugins/agentic-code/`)

Egyetlen közös forrásmappa mindkét platformhoz:

| Fájl | Platform | Szerep |
|---|---|---|
| `plugins/agentic-code/.claude-plugin/plugin.json` | Claude Code | Claude manifest (megmarad, verzió: `0.9.0`) |
| `plugins/agentic-code/hooks/hooks.json` | Claude Code | `PreToolUse` matcher: `Bash`, `${CLAUDE_PLUGIN_ROOT}/hooks/guard.py` |
| `plugins/agentic-code/plugin.json` | Antigravity (natív) | Gyökérszintű manifest (`name`, `description`, `version`, `author`) |
| `plugins/agentic-code/hooks.json` | Antigravity (natív) | Gyökérszintű hook (`matcher: "run_command"`, `command: "python3 \"./hooks/guard.py\""`) |
| `plugins/agentic-code/gemini-extension.json` | Gemini CLI (opcionális) | Külön döntés/későbbi kör, ha Gemini CLI-s telepítés is kell |

**Fontos viselkedés (ellenőrizve):**
- Ha gyökérszintű `plugin.json` és `hooks.json` is van a mappában, mind a `claude plugin validate plugins/agentic-code`, mind az `agy plugin validate plugins/agentic-code` hiba nélkül lefut (`agy` egyetlen ártalmatlan figyelmeztetést ad a `hooks/hooks.json`-ra, mivel ő a gyökérszintű `hooks.json`-t tölti be).
- **Natív Antigravity használat két módon is lehetséges lesz:**
  1. Telepítés: `agy plugin install ./plugins/agentic-code` (vagy Git URL-ről) — natív pluginként, konverzió nélkül.
  2. Közvetlen fejlesztői becsatolás (másolás nélkül): `~/.gemini/config/plugins.json` (vagy workspace `.agents/plugins.json`) `entries` listájába felvéve a repó `plugins/` mappáját, így minden itteni módosítás azonnal él.
- `scripts/lint.sh`: ha `agy` elérhető a `PATH`-on, futtassa az `agy plugin validate plugins/agentic-code` ellenőrzést is, és ellenőrizze, hogy `plugin.json` és `.claude-plugin/plugin.json` verziója megegyezik.

---

## 2. Betűjeles skill-nevek (`a-` … `r-`)

Az Antigravity skill-betöltője a számjegyes mappaneveket ütközteti; a betűjeles mappanevek (`a-`..`r-`) ellenőrzötten hiba nélkül, egyenként betöltenek és megtartják a 0.8.0-ban bevezetett fontossági sorrendet:

| Régi név | Új név | Csoport |
|---|---|---|
| `01-resume-work` | `a-resume-work` | Napi kézi indítás |
| `02-save-work` | `b-save-work` | Napi kézi lezárás |
| `03-spec` | `c-spec` | Tervezés |
| `04-unattended-run` | `d-unattended-run` | Hosszú futás |
| `05-orchestrate` | `e-orchestrate` | Párhuzamos munka |
| `06-project-setup` | `f-project-setup` | Projekt indítás / audit |
| `07-improve-workflow` | `g-improve-workflow` | Retrospektív |
| `08-tidy-notes` | `h-tidy-notes` | Jegyzet-karbantartás |
| `09-design` | `i-design` | UI tervezés |
| `10-design-review` | `j-design-review` | UI review |
| `11-seo` | `k-seo` | Keresőoptimalizálás |
| `12-security-check` | `l-security-check` | Biztonsági ellenőrzés |
| `13-privacy-check` | `m-privacy-check` | Adatvédelmi ellenőrzés |
| `14-working-mode` | `n-working-mode` | Automatikusan aktiválódó |
| `15-quality-gate` | `o-quality-gate` | Automatikusan aktiválódó |
| `16-match-the-codebase` | `p-match-the-codebase` | Automatikusan aktiválódó |
| `17-git-workflow` | `q-git-workflow` | Automatikusan aktiválódó |
| `18-commit-writing` | `r-commit-writing` | Automatikusan aktiválódó |

- Törő változás: minden belső hivatkozás (skillek, ügynökök, `f-project-setup` sablonok, `README.md`, `CLAUDE.md`/`AGENTS.md`, tesztek) frissül az új nevekre.
- A régi specek és a `docs/decisions.md` történeti szöveg, nem íródnak át.
- A `SKILL.md` frontmatter `name:` mezője mindenhol pontosan egyezik a mappanévvel.

---

## 3. Többplatformos `guard.py` hook (`plugins/agentic-code/hooks/guard.py`)

### 3.1 Bemenet (stdin) felismerése
A szkript a bejövő JSON szerkezete alapján detektálja a hívó platformot:
- **Claude Code:** `data.get("tool_input", {}).get("command")` → platform = `"claude"`
- **Antigravity:** `data.get("toolCall", {}).get("args", {}).get("CommandLine")` → platform = `"antigravity"`
- Ha egyik sincs (vagy üres a parancs): csendben kilép (nincs döntés).

### 3.2 Kimenet (stdout) formázása
- **Claude Code (`platform == "claude"`):** változatlan:
  ```json
  {
    "hookSpecificOutput": {
      "hookEventName": "PreToolUse",
      "permissionDecision": "deny",
      "permissionDecisionReason": "agentic-code guard - ..."
    }
  }
  ```
- **Antigravity (`platform == "antigravity"`):** szigorú top-level protojson:
  ```json
  {
    "decision": "deny",
    "reason": "agentic-code guard - ..."
  }
  ```
  (Mind `"deny"`, mind `"ask"` érvényes `decision` érték mindkét platformon.)

### 3.3 Guard konfiguráció keresése
A `cwd`-től felfelé haladva minden könyvtárban a két lehetséges helyet keresi:
1. `.agents/guard.json`
2. `.claude/guard.json`
(Ha egy mappában mindkettő létezik, az `.agents/guard.json` az elsődleges; visszafelé kompatibilis minden meglévő `.claude/guard.json`-t használó projekttel.)

### 3.4 AI attribution szűrés bővítése
A `git commit` és `gh pr create|edit` parancsoknál tiltott sorok kibővítése:
- `Co-Authored-By:` sorok `noreply@anthropic.com`, `noreply@google.com`, `gemini`, `claude`, `antigravity` / bot-attribúciós mintákkal (pontos regex, amely nem fog meg normál emberi szerzőt);
- `Generated with [Claude Code](...` és hasonló generált-lábléc sorok.
- Továbbra is kikapcsolható a guard fájlban `"allow_ai_attribution": true` beállítással.

### 3.5 Tesztek (`tests/test_guard.py`)
- Meglévő Claude-formátumú tesztek változatlanul zöldek maradnak.
- Új tesztesetek Antigravity stdin/stdout formátumra (`toolCall.args.CommandLine` → top-level `decision`/`reason`), `.agents/guard.json` feloldásra, és az új AI attribution mintákra.

---

## 4. Subagentek (`agents/implementer.md`, `agents/reviewer.md`)

- `model: sonnet` eltávolítása (`implementer.md`): `model: inherit` (vagy kihagyva), és a hívó (`e-orchestrate`) választja ki a költséghatékony modellt (Claude Code-ban Sonnet, Antigravity-ben `flash` / olcsóbb tier).
- `subagent: true` és `mainAgent: false` hozzáadása mindkét agent frontmatteréhez.
- `tools:` egységes YAML-listaként, mindkét platform tool-neveivel (mind a `claude plugin validate`, mind az `agy plugin validate` elfogadja):
  - `implementer.md`: `[Read, Edit, Write, Bash, Glob, Grep, read_file, edit_file, write_file, run_command, manage_task]`
  - `reviewer.md`: `[Read, Grep, Glob, Bash, read_file, run_command]`
- A szövegtörzsben `CLAUDE.md` helyett általános hivatkozás (`AGENTS.md` / `CLAUDE.md`).
- **Kockázat, amit a végén élőben ellenőrzünk:** futásidejű próbahívás mindkét platformon, hogy egyik futtatókörnyezet se utasítsa el a másik platform tool-nevét a listában. (Ha bármelyik futásidőben hibázna, külön platform-specifikus fallback terv lép életbe.)

---

## 5. `AGENTS.md` alapú projekt-setup (`f-project-setup`)

### 5.1 Új interjúkérdés (`references/interview.md`)
Melyik kódoló ágenseket tervezitek használni a projektben?
1. **Csak Claude Code**
2. **Csak Antigravity / Gemini / Cursor / Codex** (nem Claude)
3. **Több ágenst is (pl. Claude Code + Antigravity / Gemini)** — alapértelmezett javaslat többplatformos munkához

### 5.2 Generált fájlok a válasz alapján
| Választás | Fő utasításfájl | Hivatkozó wrapper fájl(ok) | Guard fájl helye (ha van prod) |
|---|---|---|---|
| Csak Claude Code | `CLAUDE.md` | — | `.claude/guard.json` |
| Csak Antigravity / Cursor / Codex | `AGENTS.md` | `GEMINI.md` (`@AGENTS.md`), ha Gemini CLI-t is használ | `.agents/guard.json` |
| Több ágens (Claude + Antigravity / Gemini) | `AGENTS.md` | `CLAUDE.md` (tartalma: `@AGENTS.md`), opcionálisan `GEMINI.md` (`@AGENTS.md`) | `.agents/guard.json` |

- Sablonok:
  - `templates/AGENTS.md`: a jelenlegi `templates/CLAUDE.md` tartalma platform-semleges nyelvezettel (`Claude may` → `Agent may`, új skill-nevek `a-`..`r-`).
  - `templates/CLAUDE.md`: rövid wrapper sablon (`@AGENTS.md`) többplatformos módhoz; Claude-only módban a teljes sablon kerül `CLAUDE.md`-be.
  - `templates/GEMINI.md`: egy soros wrapper (`@AGENTS.md`) Gemini CLI-hez.
  - `CLAUDE.local.md`: személyes beállításoknál maradhat (Claude-only) vagy `AGENTS.local.md` (gitignore-olva).
- Audit mód (`references/audit.md`, `Mode B: existing`): felismeri, ha már van `CLAUDE.md` vagy `AGENTS.md`, és többplatformos igéynél felajánlja az áttérést `AGENTS.md` + `@AGENTS.md` wrapperre (soha nem ír felül adatot jóváhagyás nélkül).

---

## 6. Skill-szövegek általánosítása és a repó saját fájljai

- **Minden skillben:**
  - `CLAUDE.md` → „the project instructions file (`AGENTS.md` or `CLAUDE.md`)” (ahol a projekt szabályaira hivatkozik).
  - `/agentic-code:01-resume-work` stb. → `/agentic-code:a-resume-work` (vagy „invoke the `a-resume-work` skill”), jelezve, hogy nem minden kliens használ `plugin:` névteret.
  - Modell-nevek (`n-working-mode`, `e-orchestrate`, `c-spec`): `Haiku / Sonnet / Opus` helyett szerep alapú megnevezés („fast/cheap model”, „balanced coding model”, „strong reasoning model”), zárójelben példával (pl. Haiku/Flash, Sonnet, Opus/Pro).
  - `e-orchestrate`: `.claude/worktrees/<chunk>` → `.worktrees/<chunk>` (és Antigravity-ben megemlíti az `invoke_subagent` `Workspace: "branch"` / `"share"` lehetőségét).
  - `d-unattended-run`: `templates/run.py` ebben a verzióban marad Claude CLI alapú, de a `SKILL.md` elején világosan jelzi, hogy a jelenlegi dispatcher a `claude` CLI-t hívja (Antigravity/Gemini CLI adapter külön későbbi feladat).
- **Ennek a repónak a saját gyökérfájljai:**
  - `AGENTS.md` létrehozása a jelenlegi `CLAUDE.md` tartalmával (frissítve az új skill-nevekre és az `agy plugin validate` parancsra), a gyökér `CLAUDE.md` pedig `@AGENTS.md` wrapper lesz.
- **Kiadás (`0.9.0`):**
  - `plugins/agentic-code/.claude-plugin/plugin.json` és `plugins/agentic-code/plugin.json` verzió: `0.9.0`.
  - `README.md`: telepítési szekció kiegészítése az Antigravity natív telepítéssel (`agy plugin install` és `plugins.json`), skill-táblázat frissítése `a-`..`r-` nevekre, új sor a „What's new” szekcióban.

---

## 7. Implementációs feladatok (javasolt sorrend)

1. **Manifestek és lint:** `plugins/agentic-code/plugin.json` és `plugins/agentic-code/hooks.json` létrehozása; `scripts/lint.sh` bővítése `agy plugin validate` + verzió-egyezés ellenőrzéssel.
2. **Többplatformos `guard.py` + tesztek:** `plugins/agentic-code/hooks/guard.py` átírása (Claude + Antigravity stdin/stdout, `.agents/guard.json` + `.claude/guard.json`, bővített AI attribution regex) és `tests/test_guard.py` bővítése.
3. **Subagentek:** `agents/implementer.md` és `agents/reviewer.md` frontmatter és szöveg frissítése.
4. **Skill mappák és belső hivatkozások átnevezése (`01-`..`18-` → `a-`..`r-`):** `git mv` mind a 18 mappán, `SKILL.md` frontmatter `name:` frissítése, minden kereszthivatkozás és teszt átírása.
5. **`f-project-setup` többplatformos bővítése:** `interview.md`, `audit.md`, `SKILL.md`, `templates/AGENTS.md`, `templates/CLAUDE.md`, `templates/GEMINI.md` frissítése.
6. **Skill-szövegek általánosítása + repó `AGENTS.md` / `CLAUDE.md` + `README.md`:** platform-semleges megfogalmazások, verzió `0.9.0`, `README.md` és `STATE.md` frissítése.

---

## 8. Végső (end-to-end) ellenőrzés

1. `scripts/check.sh` → `OK` (minden unit teszt, shell/python/JSON lint zöld).
2. `claude plugin validate .` és `claude plugin validate plugins/agentic-code` → zöld.
3. `agy plugin validate plugins/agentic-code --json` → `skills: 18`, `agents: 2`, `hooks: 1`, 0 error.
4. `git grep -E 'agentic-code:[0-9]{2}-|\b[0-1][0-9]-(resume|save|spec|unattended|orchestrate|project|improve|tidy|design|seo|security|privacy|working|quality|match|git|commit)' -- plugins/ README.md AGENTS.md` → 0 találat.
5. Kézi próba a `guard.py`-vel mindkét stdin-formátumra (egy tiltott és egy engedélyezett paranccsal, Claude és Antigravity JSON payloaddal is).
6. Natív telepítés kipróbálása Antigravity-ben (a régi konvertált `~/.gemini/config/plugins/agentic-code` cseréje natív telepítésre vagy `plugins.json`-ra), és `GetAllPlugins` ellenőrzés: mind a 18 skill, 2 agent és 1 hook betöltődik.
7. Futásidejű próbahívás egy subagentre (`reviewer` vagy `implementer`) Claude Code-ban és Antigravity-ben is az egyesített `tools:` lista igazolására.
