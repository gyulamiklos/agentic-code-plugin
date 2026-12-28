# Tervezési kapu, gyorsított futás, döntéslista, párhuzamos szálak (0.12.0)

Állapot: jóváhagyva (2026-12-28), megvalósítás alatt. Érinti: `c-spec`, `d-unattended-run`, `b-save-work`, `a-resume-work`, `q-git-workflow`.

## Cél
Kevesebb elkerülhető újramunka nagy változásoknál, hosszabb beszélgetés nélkül. A felhasználó a drága munka előtt azt a néhány dolgot dönti el, amit a kódból nem lehet kiolvasni. Ha erre nincs ideje, akkor is indíthat futást: ilyenkor az ügynök dönt, és úgy építi fel a munkát, hogy a tévedés olcsó legyen. Több feature haladhat egyszerre, külön worktree-ben, egymás zavarása nélkül.

## Mire épül
**Saját tapasztalat** (öt projekt átnézése, a jegyzet helyben van):
- A felügyelet nélküli végrehajtás megbízható: az utóbbi öt futás 82 feladata mind elkészült.
- Az újramunka két fő oka: a kinézetet és az alapfolyamatot a felhasználó csak a kész munkán látta, és ugyanaz a hibafajta több javításban tért vissza, mert a teljes felületet néző teszt a végén készült el.
- Egy projektben 94 döntésből 72 várt jóváhagyásra: ennyit senki nem néz át.
- Párhuzamos munkánál két munkamenet egyszer ugyanazt a funkciót építette meg, máskor a közös döntésnapló ütközései vittek el sok időt.

**Kutatás:**
- [Ambig-SWE](https://arxiv.org/html/2502.13069v3): hiányos feladatnál a kérdezés sokat visszahoz a teljes leíráshoz képest, de a modellek külön utasítás nélkül szinte sosem kérdeznek. A konkrét kérdés segít, a kódból kideríthető nem. Szimulált felhasználóval mérték.
- [ESEM 2026](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ESEM.2026.84), 88 052 PR: a spec megléte vagy minősége nem járt kevesebb hibával. Csak a kivonatot olvastuk, és főleg hibajegy-hivatkozásokat vizsgált, nem ügynöknek írt specet. Ezért a kapu **nem hosszabb specet** kér, hanem jobb kérdéseket, és mérjük, segít-e.
- [Property-Generated Solver](https://arxiv.org/abs/2506.18315): általános tulajdonságot ellenőrző teszttel jobb kód született, mint példákkal. A szerzők saját mérése, kis feladatokon.
- [Claude Code, bevált módszerek](https://code.claude.com/docs/en/best-practices): nagy feature előtt interjú, önálló spec, megvalósítás friss munkamenetben.
- [Claude Code, worktree-k](https://code.claude.com/docs/en/worktrees): a worktree a fájlokat választja szét; a portokról, a fejlesztői adatról és a beolvasztásról a leírás nem szól, a gitignore-olt fájlokat külön kell átvinni.
- [Ügynökök PR-jai a GitHubon](https://arxiv.org/abs/2607.04697): 747 egyidejű PR-pár újrajátszásában azonos ügynöknél 19,8%, különbözőknél 41,7% ütközött, főleg forráskódban. Csak a kivonatot olvastuk. A külön mappa tehát kevés, a fájlokat is szét kell osztani.

## Viselkedés

### A. Tervezési kapu (`c-spec`)
- [ ] A kapu csak **nagy** változásnál lép be. Nagy, ha legalább egy igaz: új felhasználói folyamat vagy felület; több szerepkör; ízlésen múlik; felügyelet nélkül fut majd. Minden másnál a `c-spec` a mostani.
- [ ] Előbb a kód felderítése, utána kérdés. Amit a kód megválaszol, azt nem kérdezi meg.
- [ ] A spec elkészülte előtt a felhasználó egy képernyőnyi összefoglalót kap, és csak javítania kell:
  1. **Ki mit csinál:** szereplőnként a folyamat lépései, a hellyel együtt (melyik felületen).
  2. **Feltevések:** legfeljebb hét, a tévedés ára szerint sorba rakva, mindegyik mellett az alapértelmezés.
  3. **Ami soha nem történhet meg:** például „privát adat nem hagyja el a gépet”.
- [ ] **Látható minta a drága rész előtt:** ízlésfüggő munkánál kattintható vázlat, állókép vagy rövid részlet. A teljes megépítés csak ennek jóváhagyása után jön.
- [ ] **Az invariánsok az első feladatban tesztté válnak.** A teszt a teljes felületet nézi (minden tábla, minden kimenet, minden végpont), nem egy példát, és bukik, ha új elem ellenőrzés nélkül marad.
- [ ] Cél: 10–20 perc, legfeljebb két kör. Vége, ha a maradék kérdés egyik feladatot sem változtatná meg.
- [ ] A spec végén „Nyitott kérdések” áll: üres, vagy mindegyiknél ott a választott alapértelmezés. Felügyelet nélküli futás csak ilyen specből indul, a gyorsított mód kivételével.

### B. Gyorsított futás (`d-unattended-run quick [cél]`)
Vészhelyzeti mód arra, amikor a felhasználónak nincs ideje tervezni vagy átnézni, de a kihagyott futás rosszabb volna.

**Indítás**
- [ ] A felhasználó dönt róla, saját belátása szerint. A `quick` szó egyben a jóváhagyás: nincs feladattábla-egyeztetés és tervezési kapu. Az ügynök nem beszéli le; egy mondatban megmondja, mi marad átnézetlen.
- [ ] Az ügynök felajánlhatja, de magától nem választhatja.
- [ ] Kérdés csak akkor van, ha nincs cél, vagy a munka pénzbe kerülne, éles rendszert vagy visszafordíthatatlan adatot érintene. Legfeljebb egy üzenet.
- [ ] **Először a beállítás:** ág, elosztó, bejelentkezés, `self-test`, zöld check. Ami a felhasználót igényli, az itt derül ki. Ezután az ügynök kiírja: „Elmehetsz.” Csak ezután tervez, indít, és megvárja az első feladat végét.

**A sor felépítése**
- [ ] A feltevések és a „soha” lista a `unattended/briefs/assumptions.md` fájlba kerülnek; minden feladat ezt olvassa.
- [ ] Sorrend: (1) invariáns-tesztek és ismert hibák; (2) egyértelmű, géppel ellenőrizhető feladatok; (3) ízlésfüggő munkából csak vázlat vagy két-három változat.
- [ ] Ami egy ízlésbeli vagy alapvető döntésre épül, `review: true` jelzést kap. Az elosztó ezt félreteszi, és a független feladatokkal megy tovább; ehhez nem kell új kód.
- [ ] Egy feladat egy önállóan visszavonható commit. Adatséma csak bővülhet; valódi adaton semmi nem fut.
- [ ] Ha kevés a biztos feladat, a sor rövid. Nem tölti ki az időt.

**Ami gyorsított módban sem marad el**
- [ ] Külön ág, nincs push, PR vagy merge; jogosultságok és homokozó a skill 4. szakasza szerint; `self-test`; az őszinteségi előszó; piros checkkel nincs kész feladat.

**Utána**
- [ ] A `STATE.md` jelzi: „gyorsított futás, átnézésre vár”, az ággal együtt. Az ágból PR csak a döntéslista átnézése után készül.
- [ ] Ha már van egy átnézetlen gyorsított futás, az ügynök az újabb előtt egyszer szól, de nem tiltja.

### C. Döntéslista a futás végén (`run.py`, `PREAMBLE.md`)
- [ ] A feladat jegyzetében kötött formájú „Decisions” rész van, soronként: `- [ask] mit döntött; mi volt a másik út; hogyan vonható vissza` vagy `- [fyi] …`.
- [ ] `ask` csak az, amit a felhasználó észrevenne, vagy később drága visszavonni: látható viselkedés, adatmodell, biztonság, jogosultság, költség. Minden más `fyi`, nem vár jóváhagyásra, és a döntésnaplóba csak akkor kerül, ha a jövőbeli munkát irányítja.
- [ ] Az elosztó minden feladat után, token nélkül összegyűjti ezeket a `STATUS.md` „For you to decide” részébe, feladatazonosítóval. A `fyi` sorokból csak a darabszám látszik. Félbemaradt futásnál is megvan a lista.
- [ ] Hiányzó vagy hibás „Decisions” rész nem állít meg semmit; a `STATUS.md` jelzi, melyik jegyzetből hiányzik.
- [ ] Reggel az ügynök az `ask` tételeket egyetlen számozott listában teszi fel, javaslattal. A válasz után a naplóban a jelölés elfogadottra vagy visszavontra változik.

### D. Állapotfájl és súrlódás (`b-save-work`)
- [ ] A `STATE.md` legfeljebb kb. 6 kB. Mentés végén a skill `wc -c`-vel megnézi, és ha több, rövidít.
- [ ] A súrlódáslistán legfeljebb hét tétel marad. Technikai tudnivaló (parancs, eszközhiba kerülőútja) a projekt jegyzetébe kerül, nem ide.
- [ ] Ha egy súrlódás másodszor fordul elő, a mentés nem új sort ír, hanem egy megoldást javasol: szkript, teszt vagy törlés. A felhasználó dönt.

### E. Párhuzamos szálak (`q-git-workflow`, `a-resume-work`, `b-save-work`)
Szál: egy feature, saját ággal, worktree-vel és munkamenettel, amelyet a felhasználó vezet. Az `e-orchestrate` ettől eltér: ott egy vezénylő oszt szét egyetlen specet.
- [ ] **Indítás előtt** az ügynök `git fetch` után megnézi a futó szálakat (`git worktree list`, távoli ágak, nyitott PR-ok). Ha a feature már készül valahol, azt folytatja, nem kezd másikat.
- [ ] **Fájlok szétosztása:** a spec felsorolja, mely területekhez nyúl. Ha két szál ugyanazt a fájlt érdemben módosítaná, az ügynök szól, és egymás utáni sorrendet vagy egy közös alap előbbi beolvasztását javasolja.
- [ ] **Létrehozás:** `git worktree add .worktrees/<szál> -b feat/<szál> origin/<alapág>`. A `.worktrees/` gitignore-olt. Utána függőségek telepítése és a szükséges gitignore-olt fájlok átvitele, név szerint. Éles kulcs és valódi adat nem megy át kérdés nélkül.
- [ ] **Saját port és saját fejlesztői adat** szálanként, a spec „Állapot” részébe írva. Két szál nem használ közös fejlesztői adatbázist.
- [ ] **A szál jegyzete a saját specje:** az „Állapot” rész tartja, mi kész, mi jön, melyik port és mappa az övé, és a szál döntéseit. A `STATE.md`-t és a döntésnaplót a szál csak a PR előtti utolsó lépésben írja át, miután az alapágat magába olvasztotta. Így ezek nem ütköznek menet közben. Közös jegyzettárnál (L1, L2) annak a szabályai érvényesek.
- [ ] **`a-resume-work`:** ha több worktree van, szálanként egy sort ír: ág, hol tart, mi vár a felhasználóra. Csak az „Állapot” részeket olvassa.
- [ ] **Beolvasztás egyenként:** előbb a kisebb, vagy amelyikre a másik épül. Minden merge után a többi szál magába olvasztja az új alapágat, és lefuttatja a checket.
- [ ] **Hány szál:** kezdésnek kettő, háromnál több nem ajánlott. A szűk hely a felhasználó átnézése: ha két kész szál vár átnézésre, az ügynök újabb helyett ezt javasolja.
- [ ] **Felügyelet nélküli futás egy szálban** futhat, amíg a felhasználó egy másikban dolgozik; a futások keretmegosztása változatlan.
- [ ] **Zárás:** beolvasztás után a worktree törlése. Előtte az ügynök megnézi a nem commitolt és a gitignore-olt fájlokat, mert ezek elvesznének; ha talál megőrzendőt, kérdez.

## Nem része
- Külön szkript vagy felület a szálak kezelésére; ágensek mérése feladattípusonként, adatbázis az állapothoz.
- A meglévő projektek jegyzeteinek takarítása és a függő döntéseik feldolgozása.
- Értesítés a futás végén.

## Terv
| Fájl | Változás |
|---|---|
| `skills/c-spec/SKILL.md` | „nagy változás” feltételei, az összefoglaló, látható minta, invariánsok, nyitott kérdések |
| `skills/d-unattended-run/SKILL.md` | `quick` a leírásban és az `argument-hint`-ben, új rövid szakasz; a 2. és 7. szakasz igazítása |
| `skills/d-unattended-run/templates/run.py` | `decisions()` a jegyzetekből, új rész a `write_status`-ban |
| `skills/d-unattended-run/templates/PREAMBLE.md`, `task.md` | a „Decisions” forma, `ask` és `fyi`; a feltevésfájl olvasása, ha van |
| `skills/d-unattended-run/references/why.md` | a fenti tapasztalat és források, projektnév nélkül |
| `skills/b-save-work/SKILL.md` | méretkorlát, súrlódásszabály, szálban a spec „Állapot” részébe ment |
| `skills/q-git-workflow/SKILL.md`, `references/parallel-threads.md` | rövid szakasz és hivatkozás; a részletek a külön fájlban, hogy ne terheljék minden feladat kontextusát |
| `skills/a-resume-work/SKILL.md` | a szálak egysoros felsorolása |
| `tests/test_unattended_run.py`, `README.md`, a két manifest | tesztek, leírás, 0.12.0 |

A `quick` nem külön skill: ugyanaz az elosztó, előszó és utóellenőrzés, csak a tervezés más. A szkriptben nincs külön mód.

## Feladatok
1. [ ] `run.py` döntéslista, előbb a tesztek: vegyes `ask` és `fyi`, hiányzó rész, hibás sor, `|` a szövegben, félbemaradt sor.
2. [ ] `PREAMBLE.md` és `task.md`: a „Decisions” forma. Teszt: a sablon példája átmegy az elosztó olvasóján.
3. [ ] `c-spec`: tervezési kapu.
4. [ ] `d-unattended-run`: gyorsított mód és a 7. szakasz.
5. [ ] `b-save-work`: méretkorlát és súrlódásszabály.
6. [ ] Párhuzamos szálak: `q-git-workflow` és a hivatkozott fájl, `a-resume-work`, `b-save-work`.
7. [ ] `why.md`, README, döntésnapló, manifestek: 0.12.0.
8. [ ] Friss `reviewer` a teljes diffre e spec alapján.

## Ellenőrzés
- `scripts/check.sh` zöld.
- Mintaprojektben `--plugin-dir`-rel: a `quick` egy kétmondatos céllal, tervkérdés nélkül eljut a futó első feladatig; az ízlésfüggő feladat `waiting-review` marad, a független elkészül; a `STATUS.md` mutatja az `ask` tételt.
- Ugyanott a `c-spec` egy nagy és egy kis feladattal: a kapu csak a nagynál lép be.
- Ugyanott két szál egyszerre: mindkettőben indul az app a saját portján, mindkettő check-je zöld, és a két ág egymás után, jegyzetütközés nélkül olvad be; az `a-resume-work` mindkettőt felsorolja.
- Adatvédelem: a `STATUS.md` gitignore-olt, új adat nem hagyja el a gépet.
- **Mérés négy hét vagy három nagy feature után:** hány kész feladatot kellett ízlés vagy félreértett folyamat miatt újracsinálni; hány `ask` döntés vár egy hétnél régebben; hány perc volt a tervezés; hány ütközés volt a szálak között. Ha az újramunka nem csökken, a kaput egyszerűsítjük vagy kivesszük.

## Nyitott kérdések
Nincs. Választott alapértelmezések, amelyeket a felhasználó felülírhat: a mód neve `quick`; a futás a parancs után külön „igen” nélkül indul; a kapu csak nagy változásnál lép be; a worktree-k helye `.worktrees/`; kezdésnek két szál.
