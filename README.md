# DESO_Lulea
Områdesstatistik på DESO nivå med fokus på Luleås delområden (DESO)


## Bostadsbestånd efter upplåtelseform

SCB:s tabeller BO0104T10N (TAB6258) och BO0104T01N2 (TAB6638) hämtas direkt från SCB:s PxWeb API 2.0 med områdeskoder i build-data.yml och bearbetas av scripts/build_housing.py. Äldre CSV-namn används inte för geografisk koppling. scripts/audit_housing.py verifierar stickprov med separata API-anrop och kontrollsummor för varje paket; samma SCB-källa används i båda fallen. De fyra upplåtelsekategorierna omfattar även uppgift saknas, inte en publicerad total. Årspaket finns i site/data/housing-deso-ÅR.json och housing-regso-ÅR.json, med gzip-komprimerade .bin-kopior. housing-manifest.json dokumenterar källor, kategorier, geografiversion, täckning och SHA256. Saknade värden lagras som null. DeSO 2018/RegSO 2020 används till 2023 och DeSO/RegSO 2025 från 2024. Paketen ingår i verifierade snapshots i GitHub Releases. Ingen automatisk jämförelse över geografibrottet eller summering av publicerade kategorier görs. Denna etapp avser endast datalagring.


### Numerisk kontroll av bostadsbestånd

Kontrollskriptet `scripts/audit_housing.py` återhämtar samtliga DeSO- och RegSO-områden i Luleå för alla källår, samt nationella stickprov. Dessutom jämförs kommunvisa summor av DeSO och RegSO med den separata kommunstatistiken TAB824 (BO0104T04), summerad över hustyper. Resultatet sparas i `site/data/housing-reconciliation.json` per år, kommun och upplåtelseform. Avvikelser redovisas utan att källvärden justeras; saknade värden ersätts inte med noll. Skillnader kan bero på geografisk täckning eller ändrad statistikversion och måste utredas innan totalsummor används som jämförelsevärden.


### Slutlig kvalitetssäkring av bostadsbestånd (etapp 74)

`scripts/audit_housing_final.py` körs även vid återanvändning av verifierade snapshots, utan nya SCB-anrop. Den kontrollerar samtliga årsvisa DeSO- och RegSO-paket, kontrollsummor, gzip, områdeskoder, källår, kategorier, giltiga värden, nollor, saknade värden samt arkiverade kommunavstämningar. Rapport: `browser-results/housing-final-audit.json`. Referensvärden från TAB824 hämtas på nytt vid fullständiga databyggen genom `audit_housing.py`, inte vid snapshotkontrollen. Skillnader mot kommunstatistik redovisas utan korrigering av källvärden.

Webbläsartesterna omfattar bostadssidan, kartor, tidsutveckling och korrelationsmatriser, inklusive samtliga 4 096 celler i det nationella maximalläget och kontroll av att byte av korrelationsvisning inte hämtar om årspaketen. `scripts/test_housing_performance.py` mäter bostadsspecifika laddningstider, trafik och cache i lokal respektive begränsad nätverksprofil. Resultat sparas som `housing-performance-samples.json` och `housing-performance-summary.json` i browser-results. Tidsmål är diagnostiska, inte publiceringsspärrar; numeriska tester och integritetskontroller måste däremot passera. Analysgränssnittet använder DeSO; RegSO-värden arkiveras och verifieras separat.


## Utbildningsnivå (etapp 75)

SCB:s Utbildningsregister, SUN: [TAB5956](https://www.statistikdatabasen.scb.se/pxweb/sv/ssd/START__UF__UF0506__UF0506D/UtbSUNBefDesoRegso/) (2015–2023) och [TAB6534](https://www.statistikdatabasen.scb.se/pxweb/sv/ssd/START__UF__UF0506__UF0506D/UtbSUNBefDesoRegsoN/) (2024–) hämtas via PxWeb API 2.0 med officiella områdeskoder. Årspaket `education-deso-ÅR.json`, `education-regso-ÅR.json` och `education-reference-ÅR.json` med gzip-komprimerade .bin-kopior. Referenspaketen bevarar publicerade kommun-, läns- och riksvärden separat, utan att summera eller blanda geografiska nivåer. Källmanifestet bevarar originaletiketter, kategorikoder, stabila semantiska kategoriroller, år, åldersgrupp, geografiversion, kontrollsummor och täckning. `check_education_packages.py` verifierar samtliga paket även vid snapshotbyggen. Fullständiga byggen sparar data i befintliga GitHub Releases-snapshots. Saknade celler lagras som null och inte som noll; uppgift om utbildningsnivå saknas är en separat publicerad kategori. Inga härledda andelar eller totalsummor lagras i denna etapp.

Metodbrott: 2015–2022 avser 25–64 år, från 2023 25–65 år. DeSO 2018/RegSO 2020 används till 2023, DeSO/RegSO 2025 från 2024. SCB anger att personer utan geografisk placering under kommunnivå har fördelats på centralorter. Utbildningsnivå är inte liktydigt med examen. Ingen könsuppdelning i dessa tabeller. Separat numerisk API-avstämning och analyser införs i efterföljande etapper.


### Numerisk verifiering av utbildningsnivå (etapp 76)

`scripts/audit_education.py` gör separata, mindre PxWeb API 2.0-anrop med ändrad ordning på variablernas urval. Samtliga Luleås DeSO och RegSO, första och sista områdeskod per län och geografisk nivå, samt alla publicerade kommun-, läns- och riksvärden återhämtas för varje källår och utbildningskategori. Exakt överensstämmelse med de lagrade värdena krävs. Detta verifierar dataöverföringen, inte källans statistiska tillförlitlighet genom en oberoende producent. Resultat sparas i `education-audit.json`.

`education-reconciliation.json` innehåller kommunvisa, länsvisa och nationella avstämningar per år och kategori mellan summerade DeSO, summerade RegSO, publicerade referensvärden och summerade publicerade kommunvärden. Saknade komponenter ger null i summeringar; inga källvärden justeras. Differenser redovisas som diagnostik, inte automatiskt som fel. Åldersbrottet 2022/2023 och geografibrottet 2023/2024 kvarstår. Fullständiga byggen hämtar nya kontrollvärden, medan kodbyggen normalt återanvänder verifierade rapporter från snapshots.

### Analyssida för utbildningsnivå (etapp 77)

`utbildningsniva.html` använder samma diagrammotor, kommunurval, referensgrupper, regression, axellås, export, histogram, nationella ranking och boxplot som bostadssidan. Årsurvalet är snittet av valda axlars tillgängliga år. Utbildningsvariabler kan kombineras med övriga källor inklusive bostadsbestånd på denna sida. Stabil kategoriroll (inte årsspecifik text) styr beräkningen. Total och andelar inkluderar uppgift om utbildningsnivå saknas; eftergymnasial totalt summerar de två eftergymnasiala kategorierna. Saknade komponenter ger null i härledda mått. Andel vid nolltotal visas inte. Utbildningsprofilen jämför summerade kompletta DeSO och redovisar täckningen; en separat figur använder publicerade kommun-, läns- och riksvärden från referenspaketet. Staplar per DeSO kan visas i antal eller andelar. Ålders- och geografibrott visas på sidan. Utbildningsdata hämtas först på utbildningssidan; årspaketen återanvänds i samma begränsade cache och gzip-laddning som övriga statistikpaket. 

`scripts/test_education_page.py` körs i Chromium mot verifierade data i ordinarie byggflöde och kontrollerar numeriska diagramvärden, härledda mått, referenser, ranking, års- och kommunurval, källkombinationer och metodbrott. Utbildningsnivå ingår också i korrelationsmatriserna (etapp 80).

### Utbildningsnivå på kartan (etapp 78)

Kartans källa Utbildningsnivå hämtar samma verifierade DeSO-årspaket och använder samma kategoriroller, antal och andelar som analyssidan. Ålder och kön är låsta till källans population; titel och metodrad visar aktuell åldersgrupp, SCB-tabell och geografiversion. Inga nya geometrier skapas: EPSG:3006 är verifierat käll-CRS och fullständiga vektorgeometrier har transformerats till EPSG:4326 för Leaflet (visning EPSG:3857). Kodkoppling och geografiversion verifieras. FA25 och SKR 2023 finns som fasta karturval för alla källor; färgklasser beräknas inom valt kartområde. För 2025 används befintlig översikt och efter behov originaldetaljer, filtrerade till valt kartområde; äldre geometri visas i original. Byten av utbildningsvariabel återanvänder årsdata och geometri. `scripts/test_education_maps.py` verifierar faktiskt visade värden, färgklasser, samtliga kategoriroller, metodbrotten och karturval mot SCB-paket samt kontrollerar gzip och geometrireuse.

### Utbildningsnivå över tid (etapp 79)

Tidsutvecklingssidan återanvänder verifierade utbildningspaket från 2015. DeSO-median med kvartiler, oviktat medel, summa av giltiga antal och viktad andel (summa kategoriantal / summa alla fem kategorier över kompletta DeSO) finns. Kommunen och övrigt jämförelseområde (län, FA25, SKR 2023 eller hela Sverige) hålls separata. Inga linjer för DeSO binds över åldersbrottet 2023 eller geografibrottet 2024. Officiella kommun-, läns- och riksvärden från separata SCB-referenspaket visas i ett eget diagram, inklusive åldersbrott men utan geografibrott för DeSO. Gzip-laddning och begränsad kolumncache återanvänds. Numeriskt webbläsartest `scripts/test_education_time.py` verifierar samtliga år, redovisningsmått, referensvärden, urval, metodbrott och cache.

### Utbildningsnivå – korrelationer (etapp 80)

Separat utbildningsmatris eller kombinerad matris med samtliga källor, i antal och andelar. Pearson r beräknas oviktat över parvis giltiga DeSO (minst tre och variation i båda variablerna). Källårens snitt används. Utbildningspopulationen saknar könsuppdelning; könsfiltret påverkar endast övriga relevanta källor. Både geografisk jämförelse, klickbart spridningsdiagram, historik och förändringsmatriser återanvänder samma variabler. Utbildningssamband bryts i historiken vid 2023 och 2024. Grundandelarna summerar till 100 %, och eftergymnasial totalt överlappar de två eftergymnasiala kategorierna; korrelationerna är deskriptiva, inte individbaserade eller kausala. Maximal kombinerad matris omfattar 71 variabler i antalsläge; cachegränsen är sju årspaket i detta läge, annars sex. `scripts/test_education_correlations.py` verifierar r och n mot de verifierade SCB-paketen och kontrollerar geometrifria, komprimerade hämtningar samt varma visningsbyten.

### Slutlig kvalitet och prestanda (etapp 81)

`scripts/audit_education_final.py` verifierar alla årsvisa utbildningspaket, SHA256/gzip, geografisk täckning, källår, kategori- och noll-/null-täckning, arkiverade API-stickprov (valda koder, cell- och nullantal) och räknar om varje kommun-, läns- och riksavstämning mot respektive publicerad referens. Avvikelser mellan geografiska nivåer redovisas som diagnostik, inte automatiskt fel; verifieringen kontrollerar att lagrade avstämningar är exakt reproducerbara. Arkiverad API-verifiering är inte en ny SCB-hämtning i ett snapshotbygge. Navigationen kontrolleras för alla nio sidor. Resultat: `browser-results/education-final-audit.json`.

Utbildningsmatristestet verifierar samtliga 5 041 värden och parvisa n i nationalmatrisen (71 variabler), i tecknat och absolut läge, med oberoende Pearsonberäkning samt kontroll av att visningsbytet inte hämtar nya årspaket. Resultat: `education-national-matrix.json`. Övriga numeriska utbildningswebbläsartester täcker analyssida, kartor och tidsutveckling. Alla numeriska kontroller är publiceringsspärrar.

`scripts/test_education_performance.py` mäter samtliga fyra utbildningsingångar, nationell översiktskarta och kombinerade matriser vid lokal respektive begränsad nätverksprofil (100 ms, 10 Mbit/s), två försök per profil. Kall start, progressiv profil, varm filterändring, överförda byte, statistik-/geometriförfrågningar och cacheposter dokumenteras i `education-performance-samples.json` och `education-performance-summary.json`. Tidsmål är diagnostiska och inte publiceringsspärrar. Underlaget gäller DeSO, medan RegSO och officiella referenser verifieras separat. SCB:s åldersbrott 2023 och DeSO-brott 2024 kvarstår.


## Arbetsmarknad och sysselsättning – BAS (etapp 82)

SCB AM0210, årligt register efter bostadens belägenhet, från 2020. Källornas metadata hämtades och kontrollades 2026-12-17. [BAS](https://www.scb.se/am0210) och [DeSO i Statistikdatabasen](https://www.scb.se/deso) ger officiell dokumentation.

| Område | DeSO/RegSO (aktuellt uttag) | Kommun/län/rike (separat uttag) | Arkiverad äldre tabell (2020–2023) |
|---|---|---|---|
| Arbetsmarknadsstatus | TAB6680 | TAB3200 | TAB5551 |
| Näringsgren SNI 2007 | TAB6681 | TAB3204 | TAB5199 |
| Sektor | TAB6682 | TAB3260 | TAB4573 |

De tre aktuella småområdestabellerna har både äldre koder och koder med suffix `_DeSO2025`/`_RegSO2025`; välj rätt version per år (2020–2023: DeSO 2018/RegSO 2020; 2024–: DeSO/RegSO 2025). Koder kontrolleras exakt mot tidigare verifierade geografipaket. De aktuella metadatauppsättningarna omfattar 5 984/6 160 DeSO, 3 363 RegSO för vardera versionen och 312 separata referensregioner. Historiska arkivtabeller anges för kommande jämförelse, men blandas inte automatiskt med den aktuella publiceringen.

`scripts/build_bas.py` lagrar årspaket `bas-{status|industry|sector}-{deso|regso|reference}-{år}.json` och identiska gzip-komprimerade `.bin`-filer, ett manifest med SHA256, källmetadata, exakta kolumnaxlar, källkoder, etiketter och täckning. `axis_order` anger kolumnordningen (kartesisk produkt av motsvarande `axes`-värden, sista axeln varierar snabbast). `rows` innehåller publicerade antal och `status` eventuella ursprungliga SCB-cellstatusar per kod och nollbaserat kolumnindex. Null är aldrig noll. Inga andelar ingår ännu. 54 paket för sex år, tre teman och tre geografiska nivåer. Alla tabeller måste ha samma sammanhängande årstäckning eller bygget stoppas.

- Status: alla tre könsval och sju publicerade åldersgrupper; 20–64 rekommenderas som fast jämförelsepopulation över tid. 16–66/20–66 införs från referensåret 2026; stickprov för 2025 visar null på småområdesnivå men publicerade nollor i rikstabellen. Bevara källvärdena men exkludera dessa ålder–år-kombinationer i kommande analyser. DeSO/RegSO har fem publicerade mått (sysselsatta, arbetslösa, arbetskraft, utanför arbetskraften och totalt). Referenstabellen har i stället separata antal studerande, pensionärer, sjuka och övriga utanför arbetskraften; motsvarande total utanför arbetskraften och andelar ska granskas i nästa etapp.
- Näringsgren: samtliga 17 publicerade kategorier inklusive total och okänd näringsgren, 15–74 år, efter bostadens belägenhet.
- Sektor: total, näringsliv och offentlig förvaltning, 15–74 år, efter bostadens belägenhet. SCB:s småområdestabell inkluderar även ej klassificerbara i näringslivet; referensdefinitionen måste avstämmas separat. Inga arbetsställebaserade värden hämtas. Födelseregion totalt för officiella referenser.
- SCB:s statistiska sekretesskydd innebär att summeringar av delar inte alltid överensstämmer med publicerade totaler. Officiell referens är inte en summering av DeSO/RegSO. Geografin bryts 2023/2024, och pensionsåldersförändringar kräver fast åldersgrupp i jämförelser.

`scripts/check_bas_packages.py` kontrollerar alla paket, kolumnordning, datatyper, null, cellstatus, geografiska koder, komprimering och SHA256 efter både fullbyggnad och återställning av verifierad release. Fullständiga paket tillverkas i GitHub Actions och ingår efter godkända kontroller och merge i befintlig beständig verified-data-release. `--sample` är endast för diagnostik och avvisas av produktionskontrollen. Nästa etapp är ny numerisk API-verifiering och geografiska avstämningar inklusive sekretessrelaterade skillnader; ingen ny analyssida publiceras i denna etapp.


## BAS – numerisk verifiering och geografiska avstämningar (etapp 83)

`scripts/audit_bas.py` gör separata SCB API 2.0-uttag med omvänd urvalsordning, annan batchstorlek och egen svarstolkning. Alla 312 referensregioner, samtliga Luleå DeSO/RegSO samt första, mittersta och sista områdeskod i varje län jämförs för alla publicerade år, tre teman och alla paketerade celler (även null, noll och SCB:s cellstatus). Exakt källmatchning är en publiceringsspärr. Detta är en ny kontroll mot samma producent, inte en oberoende statistisk källa. Äldre TAB5551/5199/4573 jämförs separat för hela Luleå 2020–2023 på gemensamma axlar; skillnader och ändrad null-status är diagnostik, inte automatiska fel.

- `bas-reconciliation.json`: alla kommuner, län och riket, per år och jämförbar kolumn: DeSO-summa, RegSO-summa, officiell referens, kommunreferenssumma och differenser. Summera endast kompletta uppsättningar. Utanför arbetskraften i referensen härleds från fyra publicerade delgrupper; näringslivskod 030 är inte nödvändigtvis definitionsidentisk. Avvikelser i SCB:s publicerade värden får aldrig tvingas till noll.
- Täckningsprofil per år, ålder, nivå och mått: noll, null och positiva värden. 16–66/20–66 före 2026 utesluts från analytiska jämförelser även om SCB:s referens innehåller nollor. 20–64 är den rekommenderade fasta åldersgruppen; 15–74 och 16–65/20–65 har måttspecifika luckor. Använd aldrig en åldersgrupps befolkningstäckning som bevis för att alla arbetsmarknadsmått finns.
- Interna diagnostiska kontroller: arbetskraft mot sysselsatta + arbetslösa, befolkning mot arbetskraft + utanför arbetskraft, summor av kön, näringsgren och sektor, samt publicerad sysselsättning 15–74 mot näringsgrenens/sektorns publicerade total.
- `bas-reference-rates.json`: SCB:s publicerade sysselsättningsgrad, arbetslöshet och arbetskraftsdeltagande i TAB3200 kontrolleras mot kvoter av publicerade antal. Skillnader i procentenheter är diagnostik. Arbetslöshet använder arbetskraft som nämnare, sysselsättningsgrad och deltagande använder befolkning. Nämnare noll eller saknat mått ger null, inte noll procent.
- `bas-audit.json`: exakt antal testade celler, null/noll/status, urval, paket- och svarshashar samt arkivavstämning. I offlinebyggen kontrolleras att audit hör till exakt samma manifest och årspaket, och hela geografiska avstämningen och referenskvoterna räknas om utan nya API-anrop.

Ingen analyssida i denna etapp. Nästa etapp bygger på godkänd numerisk kontroll och måttspecifik täckning.


## BAS – separat analyssida (etapp 84)

`arbetsmarknad.html` använder samma gemensamma utforskare som övriga DeSO-sidor: spridningsdiagram med regression och axellås, sökbar kommun, nationell ranking, histogram, boxplot, värdetabell och CSV-export. Förvalt aktuell BAS-årgång, Luleå, 20–64 år, sysselsättningsgrad mot arbetslöshet. Axlar kan kombineras med inkomst, ekonomisk standard, inkomstfördelning, demografi, bostadsbestånd och utbildning; gemensamma statistikår begränsar årsvalet. BAS-kategorier omfattar arbetsmarknadsstatus, näringsgren och sektor. Måttspecifik tillgänglighet per år styr åldersvalet (20–64 som utgångspunkt); kön gäller även BAS-profiler. Näringsgren/sektor avser 15–74 år.

BAS-värden i `bas.js` använder publicerade antal och måttspecifik nämnare: arbetslösa/arbetskraften, sysselsatta/befolkning, arbetskraft/befolkning, utanför arbetskraft/befolkning samt näringsgren eller sektor/publicerat antal sysselsatta. Ingen andel för noll eller saknad nämnare. Sammanvägda profiler beräknas som kvot av summerad täljare/nämnare över parvis giltiga DeSO; inga påtvingade totalsummor. Per-DeSO-staplar och officiella kommun-/län-/riksreferenser följer profilens tema, ålder, kön och mått. Tre officiella BAS-andelar används direkt från TAB3200, inte omräknade DeSO-summor. Sektorklassificering 030 och härlett referensmått utanför arbetskraften förklaras på sidan. Kartor, tidsutveckling och korrelationsmatriser får BAS-val i senare etapper.

`scripts/prepare_bas_ui.py` gör kompakta tillgänglighetsmetadata och lossless årsvisa officiella referensandelsfiler från verifierade auditrapporter, utan nya API-anrop. `scripts/test_bas_page.py` jämför webbläsarens numeriska värden med årsfilernas råvärden, inklusive nationell ranking, vikter, direkta SCB-referensandelar, år/ålder/kön, kommun, näringsgren, sektor, null/noll samt navigation. Tester körs som publiceringsspärr.


## BAS – kartor (etapp 85)

`kartor.html?source=bas` öppnar arbetsmarknad med förvalt senaste BAS-år, Luleå, 20–64 år, totalt och sysselsättningsgrad. Även `source=bas-status`, `source=bas-industry` och `source=bas-sector` fungerar. Samtliga tre BAS-teman finns i kartans källval. Måttspecifik tillgänglighet begränsar åldersvalet för respektive referensår, näringsgren och sektor avser 15–74 år. Kön påverkar BAS. Samma numerator/nämnare som analyssidan; andelar från publicerade småområdesantal, ingen nollfyllnad eller påtvingade totalsummor. Källa, ålder, kön och geografiversion visas på kartan. Kartutbredning (kommun/län/FA25/SKR2023/riket) är oberoende av statistiska jämförelsefilter.

Kartorna använder redan verifierade SCB-gränser (käll-CRS EPSG:3006, GeoJSON EPSG:4326, Leaflet EPSG:3857). BAS-paketets geografiversion och samtliga kanoniska koder inom valt karturval måste exakt motsvara kartans områden. Ny indelning från 2024. Samma komprimerade års- och geografipaket, lokala originalgeometrier, nationell 25 m-översikt och zoomstyrd originaldetalj som tidigare. Filtrering av statistik återanvänder geometri och bevarar kartvyn. Grått = saknat värde; fem lika breda färgklasser beräknas för valt kartområde.

`scripts/test_bas_maps.py` verifierar direktlänk, käll- och måttval, kön, åldersbegränsning, geografibrott, samtliga fem geografiska urval, samtliga tre BAS-teman, tooltip/färgklass för varje objekt, exakta originalpolygoner, växling översikt/originaldetalj, cache, samt att kartorna inte laddar Plotly eller BAS-årsdata när annan källa är vald. Numeriska/geografiska tester är publiceringsspärr.
