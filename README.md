# DESO_Lulea
Områdesstatistik på DESO nivå med fokus på Luleås delområden (DESO)


## Bostadsbestånd efter upplåtelseform

SCB:s tabeller BO0104T10N (TAB6258) och BO0104T01N2 (TAB6638) hämtas i build-data.yml och bearbetas av scripts/build_housing.py. Årspaket finns i site/data/housing-deso-ÅR.json och housing-regso-ÅR.json, med gzip-komprimerade .bin-kopior. housing-manifest.json dokumenterar källor, kategorier, geografiversion, täckning och SHA256. Saknade värden lagras som null. DeSO 2018/RegSO 2020 används till 2023 och DeSO/RegSO 2025 från 2024. Paketen ingår i verifierade snapshots i GitHub Releases. Ingen automatisk jämförelse över geografibrottet eller summering av publicerade kategorier görs. Denna etapp avser endast datalagring.
