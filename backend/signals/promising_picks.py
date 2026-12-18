"""Promising-tier research picks: the 21-input pooled model's monthly top 10% of current S&P 500
members, tracked live against SPY. Display only; never changes calls, gates or rankings.

Backtest (PIT S&P 500, 2008–2026, 10 bps, 26-session embargo) cleared t >= 2 but not t >= 3, so it
sits in the Promising tier (see statistical_validation.evidence_tier)."""
from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from config_loader import get_data_root

logger = logging.getLogger(__name__)

BACKEND = Path(__file__).resolve().parents[1]
MODEL_PATH = BACKEND / "artifacts" / "promising_model.txt"
META_PATH = BACKEND / "artifacts" / "promising_meta.json"
HOLD_SESSIONS = 21
TOP_FRAC = 0.10
FEATURES = [
    "ret_5", "ret_21", "ret_63", "rsi_14", "dist_ma_50", "dist_ma_200", "ma_50_200", "vol_21",
    "vratio_5_21", "macd_12_26_hist", "dist_hi_252", "dist_lo_252", "bb_20_pctb", "atr_14",
    "mkt_ret_21", "mkt_ret_63", "mkt_above_ma200", "mkt_vol_21", "mkt_dd_252", "rs_21", "rs_63",
]


def _dir() -> Path:
    d = Path(get_data_root()) / "research" / "promising"
    d.mkdir(parents=True, exist_ok=True)
    return d


def current_members() -> list[str]:
    from signals.alpha.universe import membership_csv_path

    m = pd.read_csv(membership_csv_path())  # /app/data is hidden by the DATA_ROOT volume in prod
    return sorted(m.loc[m["end_date"].isna() | (m["end_date"].astype(str).str.strip() == ""), "ticker"].astype(str))


def features(C: pd.DataFrame, Hi: pd.DataFrame, Lo: pd.DataFrame, V: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Same formulas as scripts/research_feature_set.py for the 21 inputs (daily dates x tickers)."""
    spy = C["SPY"]
    lr = np.log(C).diff()
    d = C.diff()
    up = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    ma20, ma50, ma200 = (C.rolling(w).mean() for w in (20, 50, 200))
    sd20 = C.rolling(20).std()
    macd = C.ewm(span=12, adjust=False).mean() - C.ewm(span=26, adjust=False).mean()
    pc = C.shift(1)
    tr = pd.concat([(Hi - Lo), (Hi - pc).abs(), (Lo - pc).abs()]).groupby(level=0).max()
    slr = np.log(spy).diff()
    f = {
        "ret_5": C / C.shift(5) - 1, "ret_21": C / C.shift(21) - 1, "ret_63": C / C.shift(63) - 1,
        "rsi_14": 100 - 100 / (1 + up / dn.replace(0, np.nan)),
        "dist_ma_50": C / ma50 - 1, "dist_ma_200": C / ma200 - 1, "ma_50_200": ma50 / ma200 - 1,
        "vol_21": lr.rolling(21).std(),
        "vratio_5_21": V.rolling(5).mean() / V.rolling(21).mean().replace(0, np.nan),
        "macd_12_26_hist": (macd - macd.ewm(span=9, adjust=False).mean()) / C,
        "dist_hi_252": C / Hi.rolling(252).max() - 1, "dist_lo_252": C / Lo.rolling(252).min() - 1,
        "bb_20_pctb": (C - (ma20 - 2 * sd20)) / (4 * sd20),
        "atr_14": tr.rolling(14).mean() / C,
        "rs_21": (C / C.shift(21) - 1).sub(spy / spy.shift(21) - 1, axis=0),
        "rs_63": (C / C.shift(63) - 1).sub(spy / spy.shift(63) - 1, axis=0),
    }
    mkt = {
        "mkt_ret_21": spy / spy.shift(21) - 1, "mkt_ret_63": spy / spy.shift(63) - 1,
        "mkt_above_ma200": (spy > spy.rolling(200).mean()).astype(float),
        "mkt_vol_21": slr.rolling(21).std() * np.sqrt(252),
        "mkt_dd_252": 1 - spy / spy.rolling(252, min_periods=60).max(),
    }
    for k, s in mkt.items():
        f[k] = pd.DataFrame(np.broadcast_to(s.to_numpy()[:, None], C.shape), index=C.index, columns=C.columns)
    return f


def _download(tickers: list[str], period: str) -> pd.DataFrame | None:
    from signals.fetcher import _download_with_crumb_retry

    raw = _download_with_crumb_retry(tickers, period=period, group_by="column", threads=True)
    if raw is None or raw.empty:
        return None
    raw.index = pd.DatetimeIndex(raw.index).tz_localize(None).normalize()
    return raw


def _load_model():
    import lightgbm as lgb

    return lgb.Booster(model_file=str(MODEL_PATH))


def build_picks(raw: pd.DataFrame | None = None) -> dict[str, Any] | None:
    members = current_members()
    if raw is None:
        raw = _download(members + ["SPY"], "2y")
    if raw is None or "SPY" not in raw["Close"].columns:
        return None
    C = raw["Close"].astype(float).where(lambda x: x > 0)
    f = features(C, raw["High"].astype(float), raw["Low"].astype(float), raw["Volume"].astype(float))
    asof = C["SPY"].dropna().index[-1]
    cols = [t for t in members if t in C.columns]
    X = pd.DataFrame({k: f[k].loc[asof, cols] for k in FEATURES})
    X = X[C.loc[asof, cols].notna()]
    X = X.dropna(thresh=len(FEATURES) - 3)
    if len(X) < 100:
        logger.warning("[promising] only %d members with features on %s", len(X), asof.date())
        return None
    pred = pd.Series(_load_model().predict(X[FEATURES].to_numpy(np.float64)), index=X.index)
    k = max(1, int(round(len(pred) * TOP_FRAC)))
    top = pred.nlargest(k)
    return {
        "as_of": asof.date().isoformat(),
        "universe_n": int(len(pred)),
        "picks": [{"ticker": t, "close": round(float(C.loc[asof, t]), 2), "rank": i + 1} for i, t in enumerate(top.index)],
        "spy_close": round(float(C.loc[asof, "SPY"]), 2),
        "trend_ok": bool(f["mkt_above_ma200"].loc[asof, "SPY"] > 0.5),
    }


def snapshots() -> list[dict[str, Any]]:
    out = []
    for p in sorted(_dir().glob("picks_*.json")):
        try:
            out.append(json.loads(p.read_text()))
        except Exception:
            logger.warning("[promising] unreadable %s", p.name)
    return out


def run_monthly(force: bool = False) -> dict[str, Any]:
    """Saves a new pick list once 21 sessions have passed since the last one."""
    snaps = snapshots()
    members = current_members()
    raw = _download(members + ["SPY"], "2y")
    if raw is None:
        return {"ok": False, "reason": "price download failed"}
    spy_dates = raw["Close"]["SPY"].dropna().index
    if snaps and not force:
        last = pd.Timestamp(snaps[-1]["as_of"])
        if int((spy_dates > last).sum()) < HOLD_SESSIONS:
            return {"ok": True, "skipped": True, "last": snaps[-1]["as_of"]}
    res = build_picks(raw)
    if not res:
        return {"ok": False, "reason": "not enough members with data"}
    (_dir() / f"picks_{res['as_of']}.json").write_text(json.dumps(res, indent=1))
    _CACHE.clear()
    logger.info("[promising] saved %d picks as of %s", len(res["picks"]), res["as_of"])
    return {"ok": True, "as_of": res["as_of"], "n": len(res["picks"])}


def score(snaps: list[dict[str, Any]], closes: pd.DataFrame) -> list[dict[str, Any]]:
    """Each list held equal-weight from its as-of close to the next list's date (or latest close)."""
    rows = []
    for i, s in enumerate(snaps):
        start = pd.Timestamp(s["as_of"])
        end = pd.Timestamp(snaps[i + 1]["as_of"]) if i + 1 < len(snaps) else None
        win = closes.loc[closes.index >= start] if end is None else closes.loc[(closes.index >= start) & (closes.index <= end)]
        if len(win) < 2:
            rows.append({"as_of": s["as_of"], "n": len(s["picks"]), "status": "open", "sessions": 0})
            continue
        rets = []
        for p in s["picks"]:
            col = win.get(p["ticker"])
            if col is None or col.dropna().empty:
                continue
            last = col.dropna().iloc[-1]
            rets.append(float(last) / float(p["close"]) - 1)
        spy = float(win["SPY"].dropna().iloc[-1]) / float(s["spy_close"]) - 1
        avg = float(np.mean(rets)) if rets else None
        in_mkt = bool(s.get("trend_ok", True))
        rows.append({
            "as_of": s["as_of"], "n": len(s["picks"]), "priced": len(rets), "sessions": int(len(win) - 1),
            "through": win.index[-1].date().isoformat(),
            "status": "complete" if end is not None else "open",
            "return_pct": round(100 * avg, 2) if avg is not None else None,
            "spy_pct": round(100 * spy, 2),
            "excess_pct": round(100 * (avg - spy), 2) if avg is not None else None,
            "trend_ok": in_mkt,
            "gated_return_pct": (round(100 * avg, 2) if in_mkt else 0.0) if avg is not None else None,
        })
    return rows


_CACHE: dict[str, Any] = {}


def cached_payload(ttl: float = 3600.0) -> dict[str, Any]:
    import time

    hit = _CACHE.get("p")
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    res = payload()
    _CACHE["p"] = (time.time(), res)
    return res


def payload() -> dict[str, Any]:
    meta = json.loads(META_PATH.read_text()) if META_PATH.exists() else {}
    snaps = snapshots()
    record: list[dict[str, Any]] = []
    if snaps:
        tickers = sorted({p["ticker"] for s in snaps for p in s["picks"]} | {"SPY"})
        first = pd.Timestamp(snaps[0]["as_of"])
        days = (pd.Timestamp(date.today()) - first).days + 10
        raw = _download(tickers, f"{max(days, 5)}d")
        if raw is not None:
            record = score(snaps, raw["Close"].astype(float))
    done = [r for r in record if r.get("status") == "complete" and r.get("excess_pct") is not None]
    live = None
    if done:
        ex = [r["excess_pct"] for r in done]
        live = {
            "months": len(done),
            "avg_excess_pct": round(float(np.mean(ex)), 2),
            "beat_spy_months": int(sum(1 for x in ex if x > 0)),
            "cum_return_pct": round(100 * (float(np.prod([1 + r["return_pct"] / 100 for r in done])) - 1), 2),
            "cum_spy_pct": round(100 * (float(np.prod([1 + r["spy_pct"] / 100 for r in done])) - 1), 2),
            "cum_gated_pct": round(100 * (float(np.prod([1 + r["gated_return_pct"] / 100 for r in done])) - 1), 2),
            "gated_cash_months": int(sum(1 for r in done if not r.get("trend_ok", True))),
        }
    return {
        "tier": meta.get("tier", "promising"),
        "backtest": meta.get("backtest"),
        "latest": snaps[-1] if snaps else None,
        "record": record,
        "live": live,
        "next_list_in_sessions": max(0, HOLD_SESSIONS - int(record[-1].get("sessions") or 0)) if record else None,
        "note": "Display only. Research picks from a model that hasn't cleared the t >= 3 bar; they don't change any call. "
                "The gated line holds cash for any month that starts with SPY below its 200-day average.",
    }
