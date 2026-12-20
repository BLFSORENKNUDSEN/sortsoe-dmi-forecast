# Strandvejr Modelcenter

Version 2 bruger et mørkt, gråt kort, valgfri farver, animeret vind, lokal prognose med fire meteogrammer og et særskilt rullefelt.

## Installation på Simply

Upload `web/modelcenter.html` til webroden. Ved brug af CARTO skal der desuden ligge en lokal `carto-config.js` i samme mappe, der sætter `window.STRANDVEJR_CARTO_KEY` til den domænebegrænsede kortnøgle. Nøglen må ikke gemmes i det offentlige repository. Uden nøgle bruges OpenStreetMap. Behold den eksisterende `modeldata` mappe som lokal reserve. Den nye side henter automatisk manifest og binære gitterdata fra den offentlige GitHub gren `modelcenter-data`. Det kræver ikke Python, FTP kode eller hemmelige nøgler på Simply.

## Automatisk opdatering

Workflowet **Update Strandvejr Modelcenter** kører kl. 00.15, 06.15, 12.15 og 18.15 UTC. Det henter seneste tilgængelige komplette GFS kørsel, kører test, gemmer webpakken som artefakt og publicerer derefter den komplette generation på en separat datagren. En ufuldstændig kørsel må ikke erstatte den publicerede prognose. En identisk eller ældre kørsel publiceres ikke igen.

Datagrenen har en enkelt rodløs commit med den nyeste og den umiddelbart forrige generation, så historikken ikke vokser fire gange dagligt. Push sker med lease, og der skrives aldrig modeldata til main. Manifest og data skiftes ved samme ref opdatering. Raw GitHub kan cache indhold i få minutter. Brugere ser nyeste tilgængelige data, når de indlæser siden igen. Lokal reserve vises tydeligt, hvis den offentlige datakilde ikke er tilgængelig.

Kortet viser sort/grå som standard. Brugeren kan slå farvelag til. Baggrundsfliser og et særskilt etikettelag kommer fra CARTO og OpenStreetMap. Ved større trafik eller kommerciel anvendelse skal vilkårene for kortfliser vurderes.

## Lokalt

```bash
pip install -r modelcenter/requirements.txt
python -m unittest discover -s tests -p test_modelcenter.py -v
mkdir -p package/modeldata
cp web/modelcenter.html package/
python modelcenter/generate.py --out package/modeldata --steps 0,6,12
python -m http.server 8080 --directory package
```
