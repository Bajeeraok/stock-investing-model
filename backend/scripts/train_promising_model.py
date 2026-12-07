"""Fits the Promising-tier pick model on the research panel and writes backend/artifacts/.

Usage: python scripts/train_promising_model.py [panel.parquet] [feature_set_research.json]
The panel comes from scripts/research_feature_set.py (PIT S&P 500, 21-session rebalance)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config_loader import get_data_root  # noqa: E402
from signals.promising_picks import FEATURES, META_PATH, MODEL_PATH  # noqa: E402
from signals.statistical_validation import evidence_tier  # noqa: E402

PARAMS = dict(n_estimators=400, learning_rate=0.03, num_leaves=31, min_child_samples=1000, subsample=0.7,
              subsample_freq=1, colsample_bytree=0.5, reg_lambda=5.0, n_jobs=8, verbose=-1, random_state=7)


def main() -> None:
    panel = Path(sys.argv[1] if len(sys.argv) > 1 else "/home/ubuntu/model_exp/fs/panel.parquet")
    res_path = Path(sys.argv[2]) if len(sys.argv) > 2 else get_data_root() / "research" / "feature_set_research.json"
    p = pd.read_parquet(panel, columns=["date", *FEATURES, "y"]).dropna(subset=["y"])
    m = lgb.LGBMRegressor(**PARAMS).fit(p[FEATURES].to_numpy(np.float64), p["y"].to_numpy())
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    m.booster_.save_model(str(MODEL_PATH))
    bt = json.loads(res_path.read_text())["models"]["baseline"]
    keep = ("months", "cagr_net_pct", "spy_cagr_pct", "avg_month_excess_net_pct", "beat_spy_months_pct",
            "worst_drawdown_pct", "spy_worst_drawdown_pct", "avg_turnover_pct", "excess_t", "deflated_sharpe", "by_period")
    meta = {
        "tier": evidence_tier(bt["excess_t"], bt["avg_month_excess_net_pct"]),
        "trained_through": str(pd.Timestamp(p["date"].max()).date()),
        "rows": int(len(p)),
        "features": FEATURES,
        "backtest": {k: bt[k] for k in keep} | {"period": "2008–2026", "cost_bps_round_trip": 10, "embargo_sessions": 26},
    }
    META_PATH.write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
