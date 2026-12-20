# Strandvejr Modelcenter

En særskilt prototype. Eksisterende GFS produkter, vindvarsling og vinterkort ændres ikke.

## Afprøvning

GitHub Actions workflowet **Build Strandvejr Modelcenter** installerer ecCodes, tester generatoren og bygger en webpakke. Download artefaktet `strandvejr-modelcenter` fra den afsluttede kørsel. Udpak den og upload `modelcenter.html` og hele mappen `modeldata` til samme mappe på Simply. Åbn derefter modelcenter.html via HTTPS. Ingen PHP eller Python kræves på Simply.

Alternativt lokalt:

```bash
pip install -r modelcenter/requirements.txt
mkdir -p package/modeldata
cp web/modelcenter.html package/
python modelcenter/generate.py --out package/modeldata --steps 0,6,12
python -m http.server 8080 --directory package
```

Default er 6 timers interval frem til 120 timer, derefter 12 timers interval frem til 384 timer. Generatoren henter en enkelt modelkørsel ad gangen. Den foretrækker NOAA AWS med byte ranges fra GRIB indeksfilen, og har NOMADS filter som reserve ved valg af modelkørsel. Ved afbrudt kørsel publiceres alene den sammenhængende del, som er hentet; manifestet angiver faktisk horisont.

Data: temperatur 2 m, vindkomponenter 10 m, vindstød ved overfladen, lufttryk ved havniveau, øjeblikkelig nedbørsintensitet (mm/t, hvis tilgængelig), temperatur 850 hPa. Vindhastighed beregnes ud fra de interpolerede komponenter. GFS data har 0,25 graders opløsning. Manglende værdier bliver ikke præsenteret som nul.

## Drift

Kortet henter manifestet og de relevante binære datafiler fra samme websted. Datafiler er adskilt efter generation. Ved upload bør de nye filer lægges i webmappen først, og manifest.json erstattes til sidst. Behold forrige generation midlertidigt, så brugere med et åbent kort kan færdiggøre deres session. Gamle generationer kan efterfølgende slettes. Workflowet producerer kun artefakter i denne prototype; det uploader ikke automatisk til Simply. Automatisk publicering er et separat næste trin, når prototypen er accepteret.

Leaflet og OpenStreetMap baggrundskort hentes eksternt. Ved større trafik bør en egnet kortudbyder vælges. Modellen er ikke en officiel varsling.
