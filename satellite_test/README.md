# Test on satellite records: the Osun River at Osogbo, 2016 to 2024

The main model in this repository is scored on simulated flood days. This folder asks a harder question with real records: **one to three days ahead, does a model that sees CHIRPS rainfall and MODIS land data find more high-flow days than the simple rule that the river will be as high as it is today?**

## Result

2,192 days from 2019 to 2024, with 128 high-flow days. Each year was forecast by a model that had seen only the years before it.

| Days ahead | | High-flow days found | Warnings that were right | F1 |
|---:|---|---:|---:|---:|
| 1 | Random Forest with river, CHIRPS and MODIS | 83% | 51% | 0.633 |
| 1 | Rule: same as today | 59% | 59% | 0.586 |
| 2 | Random Forest with river, CHIRPS and MODIS | 66% | 38% | 0.486 |
| 2 | Rule: same as today | 43% | 43% | 0.430 |
| 3 | Random Forest with river, CHIRPS and MODIS | 55% | 41% | 0.472 |
| 3 | Rule: same as today | 44% | 44% | 0.438 |

- The model finds more of the high-flow days at every lead time. One day ahead, it found 106 of the 128, and the rule found 75.
- It pays for that with false alarms. About half of its one-day warnings were wrong.
- The gain in F1 is three to six points. The 95% ranges are -0.01 to 0.11, -0.02 to 0.15, and -0.04 to 0.15, so chance has not been ruled out.
- Without a river reading, the satellite records alone do about as well as a model that knows only the time of year (F1 of 0.37 to 0.43, against 0.40).

Every model and every set of inputs is in `results.csv`, including XGBoost, a decision tree, a neural network, and logistic regression. Logistic regression did about as well as the Random Forest. The Random Forest was named as the main model before the first run.

## Data

| Table in `data/` | Source |
|---|---|
| `chirps_daily.csv`, `chirps_upstream_daily.csv` | CHIRPS v2.0 daily rainfall, averaged over the study area and over the land upstream, from NASA SERVIR ClimateSERV |
| `modis_lst.csv` | MODIS Terra land surface temperature, MOD11A2, 1 km, 8-day, from the ORNL DAAC web service |
| `modis_ndvi.csv` | MODIS Terra vegetation index, MOD13Q1, 250 m, 16-day, from the same service |
| `glofas_daily.csv` | Daily flow of the Osun just below Osogbo (7.775 N, 4.525 E), GloFAS v4 reanalysis, Copernicus Emergency Management Service, through Open-Meteo |

A MODIS composite is used only after it has ended, so no forecast sees the future.

## Limits

- GloFAS is itself a model. It is independent of CHIRPS and MODIS, and it is not a river gauge. This test uses version 4.0; version 5.0 came out in July 2026. Gauge readings from the Nigeria Hydrological Services Agency would be the right test.
- A high-flow day is a day in the top 10% of flow in the training years. It is not proof that a field was under water. [A separate project](https://github.com/AgbajeCity/osun-flood-sentinel1) maps the water itself from Sentinel-1 radar.
- This is a test on past records. The final CHIRPS product appears some weeks after the rain, so a live service has to use the preliminary one.

## Run it

```bash
pip install -r requirements.txt
python satellite_test/fetch_satellite.py       # optional: downloads the five tables again
python satellite_test/satellite_benchmark.py   # writes results.csv and results_uncertainty.json
```

Contains modified Copernicus Emergency Management Service information 2027 (GloFAS v4.0), served by [Open-Meteo](https://open-meteo.com/) under CC BY 4.0. CHIRPS: Funk et al. (2015), Scientific Data 2, 150066. MODIS products courtesy of the NASA EOSDIS Land Processes DAAC.

Author: Ayomide Agbaje
