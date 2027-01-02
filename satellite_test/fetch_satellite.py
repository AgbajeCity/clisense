"""Fetch real satellite records for the Osogbo corridor (Osun State, Nigeria), 2016 to 2024.

1. CHIRPS v2.0 daily rainfall (satellite infrared blended with rain gauges, 0.05 degree), averaged over two boxes:
   the study area (4.42 to 4.72 E, 7.62 to 7.92 N) and the land upstream of Osogbo (4.5 to 5.2 E, 7.6 to 8.1 N),
   from NASA SERVIR's ClimateSERV service.
2. MODIS Terra land surface temperature, MOD11A2 (1 km, 8-day), daytime and night-time, from the ORNL DAAC
   MODIS web service, for the 21 by 21 km block centred on Osogbo.
3. MODIS Terra vegetation index, MOD13Q1 NDVI (250 m, 16-day), from the same service.
4. River flow on the Osun just below Osogbo (7.775 N, 4.525 E), from the GloFAS v4 reanalysis of the Copernicus
   Emergency Management Service, through Open-Meteo. GloFAS is a model run that does not use CHIRPS or MODIS, so it
   is an independent reference. It is not a river gauge.

No account or key is needed. Author: Ayomide Agbaje.
Run with: python satellite_test/fetch_satellite.py   (about 40 minutes; the MODIS service is slow)
Writes five tables to satellite_test/data/
"""
import csv, datetime as dt, json, os, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
BOX = (4.42, 7.62, 4.72, 7.92)
UPSTREAM = (4.50, 7.60, 5.20, 8.10)
LAT, LON = 7.7667, 4.5667
START, END = dt.date(2016, 1, 1), dt.date(2024, 12, 31)
CS = "https://climateserv.servirglobal.net/api/"
MO = "https://modis.ornl.gov/rst/api/v1/"

def get(url, tries=6, timeout=90):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "clisense-open/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read().decode())
        except Exception as e:
            if k == tries - 1: raise
            time.sleep(4 * (k + 1))

def chirps(box, out):
    w, s, e, n = box
    geom = json.dumps({"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]})
    rows = {}
    for y in range(START.year, END.year + 1):
        q = urllib.parse.urlencode({"datatype": 0, "begintime": f"01/01/{y}", "endtime": f"12/31/{y}", "intervaltype": 0,
                                    "operationtype": 5, "dateType_Category": "default", "isZip_CurrentDataType": "false", "geometry": geom})
        job = get(CS + "submitDataRequest/?" + q)[0]
        for _ in range(200):
            p = get(CS + "getDataRequestProgress/?id=" + job)[0]
            if float(p) >= 100: break
            if float(p) < 0: raise RuntimeError("ClimateSERV refused the request for %d" % y)
            time.sleep(3)
        d = get(CS + "getDataFromRequest/?id=" + job)["data"]
        for r in d:
            m, dd, yy = r["date"].split("/"); v = r["value"]["avg"] if isinstance(r["value"], dict) else r["value"]
            rows[dt.date(int(yy), int(m), int(dd)).isoformat()] = float(v)
        print("CHIRPS", y, len(d), "days", flush=True)
    with open(os.path.join(HERE, out), "w", newline="") as f:
        c = csv.writer(f); c.writerow(["date", "rainfall_mm"]); [c.writerow([k, round(rows[k], 3)]) for k in sorted(rows)]

def modis(product, bands, out, km, scale, offset, valid):
    dates = [d["modis_date"] for d in get(f"{MO}{product}/dates?latitude={LAT}&longitude={LON}")["dates"]
             if START - dt.timedelta(20) <= dt.date.fromisoformat(d["calendar_date"]) <= END]
    jobs = [(name, band, dates[i:i + 10]) for name, band in bands for i in range(0, len(dates), 10)]
    def one(job):
        name, band, part = job
        q = urllib.parse.urlencode({"latitude": LAT, "longitude": LON, "band": band, "startDate": part[0], "endDate": part[-1],
                                    "kmAboveBelow": km, "kmLeftRight": km})
        r = [(s["calendar_date"], name, [x for x in s["data"] if valid(x)], len(s["data"])) for s in get(f"{MO}{product}/subset?{q}", timeout=240)["subset"]]
        print(product, name, part[0], part[-1], flush=True); return r
    table = {}
    with ThreadPoolExecutor(5) as pool:          # five requests at a time: the service needs most of a minute for each
        for r in pool.map(one, jobs):
            for day, name, v, n in r: table.setdefault(day, {})[name] = (round(sum(v) / len(v) * scale + offset, 4) if v else "", round(len(v) / n, 3))
    with open(os.path.join(HERE, out), "w", newline="") as f:
        c = csv.writer(f); c.writerow(["composite_start"] + [x for n, _ in bands for x in (n, n + "_valid_share")])
        for d in sorted(table): c.writerow([d] + [x for n, _ in bands for x in table[d].get(n, ("", 0))])

def glofas():
    d = get("https://flood-api.open-meteo.com/v1/flood?latitude=7.775&longitude=4.525&daily=river_discharge"
            f"&start_date={START}&end_date={END}&models=consolidated_v4")["daily"]
    key = [k for k in d if k != "time"][0]
    with open(os.path.join(HERE, "glofas_daily.csv"), "w", newline="") as f:
        c = csv.writer(f); c.writerow(["date", "discharge_m3s"]); [c.writerow(x) for x in zip(d["time"], d[key])]
    print("GloFAS", len(d["time"]), "days", flush=True)

if __name__ == "__main__":
    os.makedirs(HERE, exist_ok=True)
    what = sys.argv[1:] or ["chirps", "upstream", "glofas", "lst", "ndvi"]
    if "chirps" in what: chirps(BOX, "chirps_daily.csv")
    if "upstream" in what: chirps(UPSTREAM, "chirps_upstream_daily.csv")
    if "glofas" in what: glofas()
    if "lst" in what: modis("MOD11A2", [("lst_day_c", "LST_Day_1km"), ("lst_night_c", "LST_Night_1km")], "modis_lst.csv", 10, 0.02, -273.15, lambda x: 7500 <= x <= 65535)
    if "ndvi" in what: modis("MOD13Q1", [("ndvi", "250m_16_days_NDVI")], "modis_ndvi.csv", 10, 0.0001, 0.0, lambda x: -2000 <= x <= 10000)
