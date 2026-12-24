# agentic-code-plugin

Az `agentic-code` többplatformos (Claude Code + Antigravity) plugin forrása: skillek, a guard hook, subagentek és az `f-project-setup` sablonjai. Gyula saját projektjeihez készül, és később nyilvános lehet; GitHub-repó: `gyulamiklos/agentic-code-plugin` (nyilvános).

Kezdés: `STATE.md` (hol tartunk, egy oldal). A plugin leírása a `README.md`-ben; ez a fájl csak az állandó korlátokat tartja.

## Parancsok
```bash
scripts/check.sh                             # szintaxis, JSON, Claude + Antigravity plugin validate, tesztek; "OK" = zöld (a pre-commit hook --staged móddal futtatja)
claude --plugin-dir ./plugins/agentic-code   # a helyi, még ki nem adott változat kipróbálása Claude Code-ban
agy plugin validate ./plugins/agentic-code   # natív Antigravity validálás
git config core.hooksPath .githooks          # klónonként egyszer
```

## Amit a kódból nem látni
- A futó skillek a telepített példányból jönnek (`~/.claude/plugins/cache/agentic-code-plugin/` vagy `~/.gemini/config/plugins/agentic-code/`), nem ebből a mappából (kivéve ha a `plugins.json`, illetve Claude-ban egy helyi útvonalról hozzáadott marketplace közvetlenül ide mutat: ilyenkor a munkafa aktuális ága él, Claude-ban a következő munkamenettől vagy `/reload-plugins` után). Egy itteni változás Claude-ban push és `/plugin marketplace update agentic-code-plugin`, Antigravity-ben újratelepítés (`agy plugin install ./plugins/agentic-code`) után él; előtte `--plugin-dir`-rel vagy `agy plugin validate`-tel próbáld ki.
- Csak a `plugins/agentic-code/` kerül a felhasználókhoz. A gyökérben lévő `AGENTS.md`, `CLAUDE.md`, `STATE.md`, `docs/`, `scripts/`, `.githooks/` és `tests/` csak a fejlesztést szolgálja.
- A repó minden commitolt fájlja nyilvánosan is vállalható: nincs benne titok, személyes adat, helyi útvonal, más projekt belső részlete, és harmadik fél szövege csak a licence szerint. A kutatási jegyzetek és a forrásanyagok kivonatai a `research/` mappába kerülnek, amely gitignore-olt és csak helyben él.
- A két ügynök platformonként külön fájl, mert az eszköznevek eltérnek: `agents/` az Antigravityé, `claude-agents/` a Claude Code-é (a `.claude-plugin/plugin.json` `agents` mezője mutat rá). A szövegük azonos, a `lint.sh` ellenőrzi.
- A plugin általános: a skillekbe és a sablonokba nem kerül egyetlen projekt saját neve, útvonala vagy szabálya sem.
- A skillek, a sablonok és a README angolul íródnak; ez a fájl és a jegyzetek (`STATE.md`, `docs/`, `research/`) magyarul.
- Minden fusson a macOS-es bash 3.2-vel és a python3 standard könyvtárával, függőség nélkül.

## Kiadás
Új verzió: mindkét manifest (`plugins/agentic-code/.claude-plugin/plugin.json` és `plugins/agentic-code/plugin.json`) `version` mezője azonos értékre, és egy dátumozott, egymondatos sor a README „What's new” szakaszába (legújabb felül). A szakasz csak az utolsó hét kiadásait tartja (legalább a legutolsót), a régebbiek törlődnek; a README-ben a telepítés és a használat áll elöl. A guard hook vagy a `check.sh` / githook sablon változásához teszt kell a `tests/` alá.

## Megszeghetetlen
- Push és PR csak külön, kifejezett engedéllyel.

## Hol mi van
| Kell | Olvasd |
|---|---|
| Hol tartunk, mi a következő | `STATE.md` |
| Miért olyan, amilyen | `docs/decisions.md` |
| Egy nagyobb változás terve | `docs/specs/` |
| Mit tud a plugin, telepítés, fejlesztői parancsok | `README.md` |
| Kutatás egy készülő skillhez (helyi, nincs a gitben) | `research/` |

## Munkamód
Tömörítéskor tartsd meg a módosított fájlok listáját, a check parancsot és a nyitott döntéseket.
Az agentic-code skillek érvényesek: `n-working-mode` mindig, `o-quality-gate` és `p-match-the-codebase` kódváltoztatás előtt (a skillek szövege itt kódnak számít), `c-spec` az egy mondatnál nagyobb változáshoz, `q-git-workflow` ág, commit vagy PR előtt. Munka eleje `a-resume-work` (`/agentic-code:a-resume-work`), vége `b-save-work` (`/agentic-code:b-save-work`).
