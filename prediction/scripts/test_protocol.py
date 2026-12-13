"""Small synthetic regression checks for the offline prediction protocol."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from build_dataset import FEATURES, build_site, digest, partitions
from evaluate_remaining import scores


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def record(key, start, end, identity=None):
    changes = [] if not identity else [dict(modifiedAt=iso(start), userID=identity,
                                            requestedDeparture=iso(start + 3600), kWhRequested=10)]
    return dict(sessionID=key, connectionTime=iso(start), disconnectTime=iso(end), userInputs=changes)


def synthetic_dataset(root, variant, anchor, base):
    records = [record(f"day-{i}", base + i*86400, base + i*86400 + 3600)
               for i in range(10) if i != 8]
    records.extend([record("earlier", anchor-7200, anchor-1, "A"),
                    record("same-second", anchor-3600, anchor, "A")])
    current = record("current", anchor, anchor + (4 if variant else 3)*3600, "A")
    current.update(userID="retrospective-changed" if variant else "retrospective",
                   doneChargingTime=iso(anchor + (5000 if variant else 1000)),
                   kWhDelivered=(99 if variant else 0))
    if variant:
        current["userInputs"].append(dict(modifiedAt=iso(anchor+2400), userID="B",
                                          kWhRequested=20, requestedDeparture=iso(anchor+5000)))
    records.append(current)
    source = root / "source" / "jpl"
    source.mkdir(parents=True)
    raw = source / "sessions.jsonl"
    raw.write_text("".join(json.dumps(r)+"\n" for r in records), encoding="utf-8")
    zone = ZoneInfo("America/Los_Angeles")
    days = sorted({datetime.fromisoformat(r["connectionTime"]).astimezone(zone).date() for r in records})
    _, parts = partitions(days, zone)
    for filename, content in [("manifest.json", dict(sha256=digest(raw), api_total=len(records))),
                              ("asof-manifest.json", dict(input_sha256=digest(raw), partitions=parts))]:
        (source/filename).write_text(json.dumps(content), encoding="utf-8")
    build_site("jpl", source.parent, root/"derived")
    data = pd.read_parquet(root/"derived"/"jpl"/"decisions.parquet")
    key, = data.loc[(data.at_arrival == 1) & (data.decision_time == anchor), "sid"]
    return data[data.sid == key].set_index("decision_time")


class ProtocolTests(unittest.TestCase):
    def test_future_edits_and_outcomes_do_not_change_past_features(self):
        base = int(datetime(2020, 1, 1, 16, tzinfo=timezone.utc).timestamp())
        anchor = base + 8*86400 + 4*3600
        with tempfile.TemporaryDirectory() as temp:
            a, b = [synthetic_dataset(Path(temp)/str(i), i, anchor, base) for i in (0, 1)]
        pd.testing.assert_frame_equal(a.loc[:anchor+900, list(FEATURES)], b.loc[:anchor+900, list(FEATURES)])
        self.assertNotEqual(a.loc[anchor,"actual_remaining_connection_time_h"],
                            b.loc[anchor,"actual_remaining_connection_time_h"])
        self.assertEqual(a.loc[anchor,"user_history_n"], 1)
        self.assertEqual(a.loc[anchor+900,"user_history_n"], 2)
        self.assertEqual(a.loc[anchor, ["at_arrival","at_first_complete","at_grid"]].sum(), 3)
        self.assertEqual(b.loc[anchor+2400,"at_revision"], 1)

    def test_scoring_weights_and_interval(self):
        frame = pd.DataFrame(dict(sid=[0,0,0,1], decision_time=[100,200,300,400],
                                  actual_remaining_connection_time_h=[10.,10.,10.,2.],
                                  at_arrival=[1,0,0,1], at_first_complete=0, at_revision=0, at_grid=[0,1,1,0],
                                  user_history_n=[1,1,1,np.nan], arrival_hour=1, identity_visible=[1,1,1,0],
                                  weekend=[1,1,1,0], info_complete=[1,1,1,0]))
        for model in ("station_median","user_median","lgbm"):
            frame[model+"_point"] = 1.
        frame.loc[3,"user_median_point"] = np.nan
        for model in ("station_cond","user_fallback","lgbm_quantile"):
            for quantile, value in zip((10,50,90), (1.,2.,9.)):
                frame[f"{model}_q{quantile}"] = value
        rows = pd.DataFrame(scores(frame, "fixture", "test"))
        rows = rows[(rows.event=="all") & (rows.grouping=="all")].set_index(["model","weighting"])
        self.assertEqual(rows.loc[("station_median","session"), "mae_h"], 5)
        self.assertAlmostEqual(rows.loc[("station_median","session"), "rmse_h"], np.sqrt(41))
        self.assertEqual(rows.loc[("station_median","decision"), "mae_h"], 7)
        actual = rows.loc[("station_cond","session"),
                          ["pinball_p10_h","pinball_p50_h","pinball_p90_h","coverage_p10",
                           "coverage_p90","interval_coverage_80","interval_width_h"]].to_numpy(dtype=float)
        np.testing.assert_allclose(actual, [.5,2,.8,0,.5,.5,8])
        self.assertEqual(rows.loc[("user_median","session"), "scored_sessions"], 1)


if __name__ == "__main__":
    unittest.main()
