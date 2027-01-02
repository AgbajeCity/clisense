"""How much do satellite records add to a high-flow forecast for the Osun River at Osogbo, one to three days ahead?

Inputs, all known on the day of the forecast
  rain      CHIRPS daily rainfall: totals over 1, 3, 7, 14, 30 and 60 days, upstream of Osogbo and over the study area
  land      MODIS land surface temperature (day, night) and vegetation index, from the last composite that had ended
  season    day of the year
  river     GloFAS flow today, yesterday and three days ago (left out in the "no river reading" test)
Target      a high-flow day: GloFAS flow in the top 10% of the training years, 1, 2 or 3 days ahead
Test        each year from 2019 to 2024 is forecast by a model that was trained only on earlier years
Baselines   "repeats today" (the river is high ahead if it is high now) and a model that sees only the season

The main model is the Random Forest. This was fixed before the first run. GloFAS is a reanalysis, which is itself
a model. It is independent of CHIRPS and MODIS, and it is not a river gauge.
Author: Ayomide Agbaje. Run with: python satellite_test/satellite_benchmark.py   (about 10 minutes)
"""
import json, os, warnings
import numpy as np, pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, precision_score, recall_score, average_precision_score
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier
from xgboost import XGBClassifier
warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
SEED, TEST_YEARS, LEADS = 42, range(2019, 2025), (1, 2, 3)

def load():
    d = pd.read_csv(os.path.join(DATA, "glofas_daily.csv"), parse_dates=["date"]).set_index("date")
    up = pd.read_csv(os.path.join(DATA, "chirps_upstream_daily.csv"), parse_dates=["date"]).set_index("date")["rainfall_mm"]
    lo = pd.read_csv(os.path.join(DATA, "chirps_daily.csv"), parse_dates=["date"]).set_index("date")["rainfall_mm"]
    for n in (1, 3, 7, 14, 30, 60): d[f"rain_up_{n}d"] = up.rolling(n, min_periods=1).sum().reindex(d.index)
    for n in (1, 3, 7): d[f"rain_local_{n}d"] = lo.rolling(n, min_periods=1).sum().reindex(d.index)
    for f, span, cols in (("modis_lst.csv", 8, ["lst_day_c", "lst_night_c"]), ("modis_ndvi.csv", 16, ["ndvi"])):
        m = pd.read_csv(os.path.join(DATA, f), parse_dates=["composite_start"]).set_index("composite_start")
        for c in cols:
            s = m[c].where(m[c + "_valid_share"] >= 0.05)            # a composite with almost no clear pixels is skipped
            s.index = s.index + pd.Timedelta(days=span)               # usable only after the composite has ended
            d[c] = s.dropna().reindex(d.index.union(s.dropna().index)).ffill().reindex(d.index)
    w = 2 * np.pi * d.index.dayofyear / 365.25
    d["season_sin"], d["season_cos"] = np.sin(w), np.cos(w)
    q = d["discharge_m3s"]
    d["river_0"], d["river_1"], d["river_3"], d["river_rise"] = q, q.shift(1), q.shift(3), q - q.shift(1)
    return d

RAIN = [f"rain_up_{n}d" for n in (1, 3, 7, 14, 30, 60)] + [f"rain_local_{n}d" for n in (1, 3, 7)]
LAND, SEASON, RIVER = ["lst_day_c", "lst_night_c", "ndvi"], ["season_sin", "season_cos"], ["river_0", "river_1", "river_3", "river_rise"]
SETS = {"season only": SEASON, "satellites, no river reading": SEASON + RAIN + LAND, "river only": SEASON + RIVER,
        "river and CHIRPS": SEASON + RIVER + RAIN, "river, CHIRPS and MODIS": SEASON + RIVER + RAIN + LAND}
MODELS = {
    "Random Forest": lambda: RandomForestClassifier(n_estimators=400, max_depth=8, min_samples_leaf=5, class_weight="balanced_subsample", n_jobs=4, random_state=SEED),
    "XGBoost": lambda: XGBClassifier(n_estimators=300, learning_rate=0.05, max_depth=4, subsample=0.8, colsample_bytree=0.8, eval_metric="logloss", n_jobs=4, random_state=SEED),
    "Decision Tree": lambda: DecisionTreeClassifier(max_depth=5, min_samples_leaf=15, class_weight="balanced", random_state=SEED),
    "Neural network": lambda: make_pipeline(StandardScaler(), MLPClassifier((32, 16), early_stopping=True, max_iter=800, random_state=SEED)),
    "Logistic regression": lambda: make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=2000)),
}

def cut(make, X, y, years):
    """Choose the decision threshold on training years only: fit on all but the last one, tune on the last one."""
    last = years == years.max(); grid = np.arange(0.1, 0.91, 0.05)
    if y[~last].sum() < 5 or y[last].sum() < 5: return 0.5
    p = make().fit(X[~last], y[~last]).predict_proba(X[last])[:, 1]
    return float(grid[int(np.argmax([f1_score(y[last], p >= g, zero_division=0) for g in grid]))])

def run():
    d, rows, keep = load(), [], {}
    for h in LEADS:
        ahead = d["discharge_m3s"].shift(-h); base = d.assign(ahead=ahead).dropna()
        yr = (base.index + pd.Timedelta(days=h)).year.to_numpy()     # the year of the day that is forecast
        out = {}
        for Y in TEST_YEARS:
            tr, te = (yr < Y), (yr == Y); t = np.quantile(d.loc[d.index.year < Y, "discharge_m3s"], 0.90)
            y = (base["ahead"] >= t).astype(int).to_numpy()
            out.setdefault("truth", []).append(pd.Series(y[te], base.index[te]))
            out.setdefault(("repeats today", ""), []).append(pd.Series((base["river_0"] >= t).astype(int).to_numpy()[te], base.index[te]))
            for s, cols in SETS.items():
                X = base[cols].to_numpy()
                for m, make in MODELS.items():
                    if m != "Random Forest" and s != "river, CHIRPS and MODIS": continue
                    c = cut(make, X[tr], y[tr], yr[tr]); p = make().fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]
                    out.setdefault((m, s), []).append(pd.Series((p >= c).astype(int), base.index[te])); out.setdefault((m, s, "p"), []).append(pd.Series(p, base.index[te]))
        T = pd.concat(out["truth"]).to_numpy(); idx = pd.concat(out["truth"]).index
        for k in [k for k in out if k != "truth" and len(k) == 2]:
            P = pd.concat(out[k]).to_numpy(); r = dict(lead_days=h, model=k[0], inputs=k[1] or "today's flow", days=len(T), high_days=int(T.sum()),
                precision=precision_score(T, P, zero_division=0), recall=recall_score(T, P), f1=f1_score(T, P))
            if k + ("p",) in out: r["avg_precision"] = average_precision_score(T, pd.concat(out[k + ("p",)]).to_numpy())
            rows.append(r); keep[(h,) + k] = pd.Series(P, idx)
        keep[(h, "truth")] = pd.Series(T, idx); print("lead", h, "done", flush=True)
    R = pd.DataFrame(rows).round(3); R.to_csv(os.path.join(HERE, "results.csv"), index=False)
    # month blocks keep runs of wet days together when the gain over "repeats today" is resampled
    rng, gains = np.random.default_rng(SEED), {}
    for h in LEADS:
        T, A, B = keep[(h, "truth")], keep[(h, "Random Forest", "river, CHIRPS and MODIS")], keep[(h, "repeats today", "")]
        C = keep[(h, "Random Forest", "river only")]; g = T.index.to_period("M"); blocks = [np.where(g == m)[0] for m in g.unique()]; a, b = [], []
        for _ in range(2000):
            i = np.concatenate([blocks[j] for j in rng.integers(0, len(blocks), len(blocks))]); t = T.to_numpy()[i]
            if t.sum() == 0: continue
            f = lambda s: f1_score(t, s.to_numpy()[i], zero_division=0); fa = f(A); a.append(fa - f(B)); b.append(fa - f(C))
        gains[h] = {"over_repeats_today_95pc": [round(float(x), 3) for x in np.percentile(a, [2.5, 97.5])], "over_river_only_95pc": [round(float(x), 3) for x in np.percentile(b, [2.5, 97.5])]}
    json.dump(gains, open(os.path.join(HERE, "results_uncertainty.json"), "w"), indent=1); print(R.to_string(index=False)); print(json.dumps(gains))

if __name__ == "__main__": run()
