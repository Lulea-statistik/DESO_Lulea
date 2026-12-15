# DESO_Lulea
Områdesstatistik på DESO nivå med fokus på Luleås delområden (DESO)


## Bostadsbestånd efter upplåtelseform

SCB:s tabeller BO0104T10N (TAB6258) och BO0104T01N2 (TAB6638) hämtas direkt från SCB:s PxWeb API 2.0 med områdeskoder i build-data.yml och bearbetas av scripts/build_housing.py. Äldre CSV-namn används inte för geografisk koppling. scripts/audit_housing.py verifierar stickprov med separata API-anrop och kontrollsummor för varje paket; samma SCB-källa används i båda fallen. De fyra upplåtelsekategorierna omfattar även uppgift saknas, inte en publicerad total. Årspaket finns i site/data/housing-deso-ÅR.json och housing-regso-ÅR.json, med gzip-komprimerade .bin-kopior. housing-manifest.json dokumenterar källor, kategorier, geografiversion, täckning och SHA256. Saknade värden lagras som null. DeSO 2018/RegSO 2020 används till 2023 och DeSO/RegSO 2025 från 2024. Paketen ingår i verifierade snapshots i GitHub Releases. Ingen automatisk jämförelse över geografibrottet eller summering av publicerade kategorier görs. Denna etapp avser endast datalagring.


### Numerisk kontroll av bostadsbestånd

Kontrollskriptet `scripts/audit_housing.py` återhämtar samtliga DeSO- och RegSO-områden i Luleå för alla källår, samt nationella stickprov. Dessutom jämförs kommunvisa summor av DeSO och RegSO med den separata kommunstatistiken TAB824 (BO0104T04), summerad över hustyper. Resultatet sparas i `site/data/housing-reconciliation.json` per år, kommun och upplåtelseform. Avvikelser redovisas utan att källvärden justeras; saknade värden ersätts inte med noll. Skillnader kan bero på geografisk täckning eller ändrad statistikversion och måste utredas innan totalsummor används som jämförelsevärden.
