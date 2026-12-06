"""Rule checker for the ticker detail page.

Each rule compares numbers the page shows in more than one place (or against hard
invariants: stops below price, bands at/below spot, fresh data…). Findings are
deterministic so the same bug is caught every run; new bugs become new rules.
"""

from __future__ import annotations

import re

import json
import os
import logging
import math
import threading
import time
from datetime import date, datetime, timezone
from typing import Any, Callable, Iterable

logger = logging.getLogger(__name__)

HORIZONS = ("short", "medium", "long")
HORIZON_MODE = {"short": "Scout", "medium": "Swing", "long": "Owner"}
MAX_BAND_WIDTH_PCT = {"short": 12.0, "medium": 12.0}
BUY_WORDS = ("BUY", "ADD", "ACCUMULATE")


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _pct(a: float, b: float) -> float:
    return 100.0 * (a - b) / b if b else 0.0


class _Collector:
    def __init__(self, ticker: str) -> None:
        self.ticker = ticker
        self.findings: list[dict[str, Any]] = []

    def add(self, rule: str, severity: str, message: str, **values: Any) -> None:
        self.findings.append(
            {"ticker": self.ticker, "rule": rule, "severity": severity, "message": message, "values": values}
        )


def _price(detail: dict) -> float | None:
    for k in ("live_price", "current_price"):
        x = _f(detail.get(k))
        if x is not None and x > 0:
            return x
    return None


def _horizons(detail: dict) -> dict[str, dict]:
    inv = detail.get("investor_summary") or {}
    return {h: (inv.get("horizons") or {}).get(h) or {} for h in HORIZONS}


def _retail(detail: dict) -> dict:
    return (detail.get("investor_summary") or {}).get("retail_action") or {}


def _walk_non_finite(obj: Any, path: str = "", out: list[str] | None = None, limit: int = 5) -> list[str]:
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(obj, float) and not math.isfinite(obj):
        out.append(path or "<root>")
    elif isinstance(obj, str) and obj.strip().lower() in ("nan", "inf", "-inf", "$nan", "nan%"):
        out.append(path or "<root>")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("price_history", "ohlcv_close"):
                continue
            _walk_non_finite(v, f"{path}.{k}" if path else str(k), out, limit)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:200]):
            _walk_non_finite(v, f"{path}[{i}]", out, limit)
    return out


# ── rules ────────────────────────────────────────────────────────────────────

def rule_price_consistency(d: dict, c: _Collector, row: dict | None) -> None:
    p = _price(d)
    if p is None:
        c.add("price_missing", "error", "No current price on the page")
        return
    pa = d.get("position_advice") or {}
    pap = _f(pa.get("price"))
    if pap and abs(_pct(pap, p)) > 1.0:
        c.add("price_mismatch_position_advice", "warn",
              f"Position sizing uses ${pap:.2f} but the header shows ${p:.2f}", sizing_price=pap, price=p)
    lo, hi = _f(d.get("low_52w")), _f(d.get("high_52w"))
    if lo and hi and (p < lo * 0.98 or p > hi * 1.02):
        c.add("price_outside_52w", "warn", f"Price ${p:.2f} outside 52w range ${lo:.2f}–${hi:.2f}",
              price=p, low_52w=lo, high_52w=hi)


def _blocking_gates(ra: dict) -> list[dict]:
    """Gates that decide go/no-go: the primary set, never advisory ones like confidence."""
    gates = [g for g in (ra.get("gates") or []) if isinstance(g, dict)]
    primary = set(ra.get("primary_gate_ids") or [])
    picked = [g for g in gates if g.get("id") in primary] if primary else gates
    return [g for g in picked if not g.get("advisory")]


def rule_gate_consistency(d: dict, c: _Collector, row: dict | None) -> None:
    ra = _retail(d)
    gates = ra.get("gates") or []
    mode = ra.get("entry_mode")
    primary = _blocking_gates(ra)
    passed = sum(1 for g in primary if g.get("pass"))
    gp = d.get("gates_passed")
    if isinstance(gp, (int, float)) and primary and int(gp) != passed:
        c.add("gate_count_mismatch", "info", f"Header says {int(gp)} gates passed, gate list shows {passed}/{len(primary)}",
              header=gp, listed=passed, total=len(primary))
    gng = ra.get("go_no_go")
    if mode == "full_go" and gng not in (None, "go"):
        c.add("go_no_go_mismatch", "error", f"Entry mode full_go but go/no-go is {gng}", entry_mode=mode, go_no_go=gng)
    if mode == "hard_lock" and gng == "go":
        c.add("go_no_go_mismatch", "error", "Entries locked but go/no-go says go", entry_mode=mode, go_no_go=gng)
    if mode == "hard_lock" and (_f(ra.get("max_sizing_pct")) or 0) > 0:
        c.add("sizing_while_locked", "error", f"Entries locked but max sizing is {ra.get('max_sizing_pct')}%",
              max_sizing_pct=ra.get("max_sizing_pct"))
    pa = d.get("position_advice") or {}
    if pa.get("entry_mode") and mode and pa.get("entry_mode") != mode:
        c.add("position_advice_entry_mode", "error",
              f"Sizing card uses entry mode {pa.get('entry_mode')}, verdict uses {mode}",
              sizing=pa.get("entry_mode"), verdict=mode)
    if mode == "hard_lock" and (pa.get("buy") or {}).get("allowed"):
        c.add("buy_allowed_while_locked", "error", "Sizing card allows a buy while entries are locked")
    if row is not None:
        lm = (row.get("retail_status") or {}).get("entry_mode") or row.get("entry_mode")
        buyable = {"full_go", "starter_only", "go"}
        if lm and mode and ((lm in buyable) != (mode in buyable)):
            c.add("list_vs_detail_entry_mode", "error",
                  f"Signals list says {lm}, ticker page says {mode}", list=lm, detail=mode)
        lg = row.get("gates_passed")
        if isinstance(lg, (int, float)) and primary and int(lg) != passed:
            c.add("list_vs_detail_gates", "warn",
                  f"Signals list shows {int(lg)}/{len(primary)} gates, ticker page {passed}/{len(primary)}",
                  list=lg, detail=passed)


def rule_verdict_vs_entry(d: dict, c: _Collector, row: dict | None) -> None:
    ra = _retail(d)
    if ra.get("entry_mode") != "hard_lock":
        return
    for h, hv in _horizons(d).items():
        v = str(hv.get("verdict") or "").upper()
        if any(w == v or v.startswith(w + " ") for w in BUY_WORDS):
            c.add("buy_verdict_while_locked", "warn",
                  f"{HORIZON_MODE[h]} horizon verdict is {v} but entries are locked (No new entries)",
                  horizon=h, verdict=v)


def rule_bands(d: dict, c: _Collector, row: dict | None) -> None:
    p = _price(d)
    if p is None:
        return
    for h, hv in _horizons(d).items():
        ez = hv.get("entry_zone") or {}
        lo, hi = _f(ez.get("low")), _f(ez.get("high"))
        mode = HORIZON_MODE[h]
        if lo is None or hi is None:
            continue
        if lo <= 0 or hi <= 0 or lo > hi + 1e-6:
            c.add("band_invalid", "error", f"{mode} band ${lo}–${hi} is invalid", horizon=h, low=lo, high=hi)
            continue
        # Owner (long) bands are threshold ceilings; the page clamps tiers above spot to "at spot".
        if h != "long" and hi > p * 1.01:
            c.add("band_above_price", "error", f"{mode} band top ${hi:.2f} is above price ${p:.2f} (chasing)",
                  horizon=h, high=hi, price=p)
        max_add = _f(ez.get("max_add"))
        if h == "long" and max_add is not None and hi > max_add + 0.02:
            c.add("owner_band_above_max_add", "error",
                  f"Owner band top ${hi:.2f} is above the max add ${max_add:.2f}", horizon=h, high=hi, max_add=max_add)
        width = 100.0 * (hi - lo) / p  # same basis as the band-width cap in horizon_entry_calculator
        cap = MAX_BAND_WIDTH_PCT.get(h)
        if cap and width > cap + 0.1:
            c.add("band_too_wide", "warn", f"{mode} band is {width:.1f}% of price wide (cap {cap:.0f}%)",
                  horizon=h, width_pct=round(width, 1))
        levels = ez.get("levels") or []
        entry_levels = [lv for lv in levels if lv.get("role") == "entry"]
        outside = [lv for lv in entry_levels if (_f(lv.get("price")) or 0) < lo * 0.995 or (_f(lv.get("price")) or 0) > hi * 1.005]
        if outside and len(outside) == len(entry_levels):
            lv = outside[0]
            c.add("levels_outside_band", "warn",
                  f"{mode} band ${lo:.2f}–${hi:.2f} but its add level '{lv.get('label')}' is ${_f(lv.get('price')) or 0:.2f}",
                  horizon=h, low=lo, high=hi, level=lv.get("price"))
        for lv in levels:
            tp, md = lv.get("touch_pct"), lv.get("median_days")
            tpf = _f(tp)
            if tp is not None and (tpf is None or not (0 <= tpf <= 100)):
                c.add("touch_odds_invalid", "error", f"{mode} level touch odds {tp}", horizon=h, touch_pct=tp)
            if md is not None and (_f(md) is None or _f(md) < 0):
                c.add("touch_odds_invalid", "error", f"{mode} level median days {md}", horizon=h, median_days=md)
            for k in ("similar_touch_pct", "after_touch_up_pct", "stop_first_pct", "target_first_pct"):
                v = lv.get(k)
                if v is not None and (_f(v) is None or not (0 <= _f(v) <= 100)):
                    c.add("level_stat_invalid", "error", f"{mode} level {k} {v}", horizon=h, field=k, value=v)
            sf, tf = _f(lv.get("stop_first_pct")), _f(lv.get("target_first_pct"))
            if sf is not None and tf is not None and sf + tf > 100:
                c.add("level_stat_invalid", "error", f"{mode} level stop-first {sf}% + target-first {tf}% > 100%",
                      horizon=h, stop_first_pct=sf, target_first_pct=tf)


def rule_stops_targets(d: dict, c: _Collector, row: dict | None) -> None:
    p = _price(d)
    if p is None:
        return
    for h, hv in _horizons(d).items():
        mode = HORIZON_MODE[h]
        sl, tg = _f(hv.get("stop_loss")), _f(hv.get("target"))
        if sl is not None and sl >= p:
            c.add("stop_above_price", "info", f"{mode} stop ${sl:.2f} is at/above price ${p:.2f}",
                  horizon=h, stop=sl, price=p)
        ez_hi = _f((hv.get("entry_zone") or {}).get("high"))
        fill = min(p, ez_hi) if ez_hi else p  # pullback plans are measured from the band fill
        if tg is not None and tg <= fill:
            c.add("target_below_price", "warn", f"{mode} target ${tg:.2f} is at/below entry ${fill:.2f}",
                  horizon=h, target=tg, price=p)
        elif tg is not None and tg <= p:
            c.add("target_below_spot", "warn",
                  f"{mode} target ${tg:.2f} is below price ${p:.2f}; only reachable from a pullback fill",
                  horizon=h, target=tg, price=p)
        if sl is not None and tg is not None and sl >= tg:
            c.add("stop_above_target", "error", f"{mode} stop ${sl:.2f} ≥ target ${tg:.2f}", horizon=h)
    sb = _f(d.get("suggested_buy_price"))
    if sb and sb > p * 1.01:
        c.add("suggested_buy_above_price", "warn", f"Suggested buy ${sb:.2f} is above price ${p:.2f}", suggested=sb)


def rule_valuation(d: dict, c: _Collector, row: dict | None) -> None:
    p = _price(d)
    inv = d.get("investor_summary") or {}
    fv = _f(inv.get("fair_value"))
    ra = _retail(d)
    ap = _f(ra.get("assessment_pct"))
    if p and fv and fv > 0 and ap is not None and ap != 0:
        expect = _pct(fv, p)
        if abs(expect - ap) > 2.0:
            c.add("valuation_mismatch", "warn",
                  f"Valuation gate uses {ap:.1f}% upside but fair value ${fv:.2f} vs price ${p:.2f} is {expect:.1f}%",
                  gate_upside=ap, implied_upside=round(expect, 1), fair_value=fv, price=p)


def rule_confidence(d: dict, c: _Collector, row: dict | None) -> None:
    a = _f(d.get("model_confidence_pct"))
    b = _f((d.get("investor_summary") or {}).get("model_confidence_pct"))
    if a is not None and b is not None and abs(a - b) > 1.0:
        c.add("confidence_mismatch", "warn", f"Confidence {a:.0f}% in header vs {b:.0f}% in summary", header=a, summary=b)


def rule_freshness(d: dict, c: _Collector, row: dict | None, today: date | None = None) -> None:
    today = today or date.today()
    hmm = ((d.get("confidence") or {}).get("hmm") or {}) if isinstance(d.get("confidence"), dict) else {}
    ec = hmm.get("earnings_context") or {}
    days = _f(ec.get("days_since_earnings"))
    if days is not None and days > 130:
        c.add("earnings_date_stale", "warn",
              f"Most recent earnings date used by the regime model is {ec.get('most_recent_earnings_date')} ({int(days)} days ago)",
              date=ec.get("most_recent_earnings_date"), days=int(days))
    earn = d.get("earnings") or {}
    nxt = earn.get("next_date") or earn.get("next_earnings_date") if isinstance(earn, dict) else None
    if isinstance(nxt, str) and len(nxt) >= 10:
        try:
            nd = datetime.strptime(nxt[:10], "%Y-%m-%d").date()
            if (today - nd).days > 3:
                c.add("next_earnings_in_past", "warn", f"Next earnings date {nxt[:10]} is in the past", next_date=nxt[:10])
        except ValueError:
            pass
    dy = _f(d.get("dividend_yield"))
    if dy is not None and (dy < 0 or dy > 15):
        c.add("dividend_yield_invalid", "warn", f"Dividend yield {dy}%", dividend_yield=dy)
    se = d.get("sanity_errors") or []
    if se:
        c.add("sanity_errors", "info", f"Built-in data checks flagged: {', '.join(map(str, se))[:200]}", errors=se)
    bad = _walk_non_finite(d)
    if bad:
        c.add("non_finite_values", "error", f"NaN/inf in fields: {', '.join(bad)}", fields=bad)


KNOWN_ENTRY_MODES = {"full_go", "starter_only", "hard_lock", "go", "watch", "protect"}
WINDOW_BY_HORIZON = {"short": 20, "medium": 63, "long": 252}


def rule_ranges(d: dict, c: _Collector, row: dict | None) -> None:
    """Values that must sit inside a fixed range wherever they appear."""
    inv = d.get("investor_summary") or {}
    checks = [
        ("score", d.get("score"), 0, 100),
        ("model_confidence_pct", d.get("model_confidence_pct"), 0, 100),
        ("rsi", d.get("rsi"), 0, 100),
        ("regime_bull_pct", inv.get("regime_bull_pct"), 0, 100),
        ("max_sizing_pct", _retail(d).get("max_sizing_pct"), 0, 100),
    ]
    for h, hv in _horizons(d).items():
        checks.append((f"{h}.ml_prob", hv.get("ml_prob"), 0, 100))
    for name, v, lo, hi in checks:
        x = _f(v)
        if x is not None and not (lo <= x <= hi):
            c.add("value_out_of_range", "error", f"{name} = {x} (must be {lo}–{hi})", field=name, value=x)
    lo52, hi52 = _f(d.get("low_52w")), _f(d.get("high_52w"))
    if lo52 is not None and hi52 is not None and lo52 > hi52:
        c.add("range_52w_inverted", "error", f"52w low ${lo52} above 52w high ${hi52}")
    for k in ("ma20", "ma50", "ma200", "atr14"):
        x = _f(d.get(k))
        if x is not None and x <= 0:
            c.add("indicator_non_positive", "error", f"{k} = {x}", field=k)
    beta = _f(d.get("beta"))
    if beta is not None and not (-3 <= beta <= 6):
        c.add("beta_implausible", "warn", f"Beta {beta}", beta=beta)
    dm = _f(d.get("daily_move_pct"))
    if dm is not None and abs(dm) > 40:
        c.add("daily_move_implausible", "warn", f"Daily move {dm:.1f}%", daily_move_pct=dm)


def rule_live_vs_cached(d: dict, c: _Collector, row: dict | None) -> None:
    """Live quote, cached close and the Signals list row should describe the same stock state."""
    lp, cp = _f(d.get("live_price")), _f(d.get("current_price"))
    if lp and cp and abs(_pct(lp, cp)) > 15:
        c.add("live_vs_cached_price", "warn", f"Live ${lp:.2f} vs cached ${cp:.2f} ({_pct(lp, cp):+.1f}%)",
              live=lp, cached=cp)
    if row is None:
        return
    p = _price(d)
    rp = _f(row.get("current_price") or row.get("price"))
    if p and rp and abs(_pct(rp, p)) > 5:
        c.add("list_vs_detail_price", "warn", f"Signals list price ${rp:.2f} vs page ${p:.2f}", list=rp, detail=p)
    rs, ds = _f(row.get("score")), _f(d.get("score"))
    if rs is not None and ds is not None and abs(rs - ds) > 10:
        c.add("list_vs_detail_score", "warn", f"Signals list score {rs:.0f} vs page {ds:.0f}", list=rs, detail=ds)
    rr, dr = row.get("regime"), d.get("regime")
    if rr and dr and str(rr).upper() != str(dr).upper():
        c.add("list_vs_detail_regime", "warn", f"Signals list regime {rr} vs page {dr}", list=rr, detail=dr)


def rule_entry_state(d: dict, c: _Collector, row: dict | None) -> None:
    """Entry mode, headline, gate flags and the overall verdict must tell one story."""
    ra = _retail(d)
    mode = ra.get("entry_mode")
    gates = ra.get("gates") or []
    if mode and mode not in KNOWN_ENTRY_MODES:
        c.add("entry_mode_unknown", "warn", f"Unknown entry mode {mode}", entry_mode=mode)
    failing = [g.get("id") for g in gates if not g.get("pass")]
    blocking_failing = [g.get("id") for g in _blocking_gates(ra) if not g.get("pass")]
    if mode == "full_go" and blocking_failing:
        c.add("full_go_with_failing_gate", "error", f"full_go but gates fail: {', '.join(map(str, blocking_failing))}",
              failing=blocking_failing)
    if mode == "hard_lock" and gates and not failing:
        c.add("locked_with_all_gates_passing", "warn", "Entries locked but every listed gate passes")
    lc = ra.get("gates_locked_count")
    primary = set(ra.get("primary_gate_ids") or [])
    counted = [g for g in failing if g in primary] if primary else failing
    if isinstance(lc, (int, float)) and gates and int(lc) != len(counted):
        c.add("locked_count_mismatch", "warn", f"Says {int(lc)} gates locked, list shows {len(counted)} failing",
              said=lc, listed=len(counted))
    for g in gates:
        if "gate_cleared" in g and bool(g.get("gate_cleared")) != bool(g.get("pass")):
            c.add("gate_flag_mismatch", "warn", f"Gate {g.get('id')}: pass={g.get('pass')} cleared={g.get('gate_cleared')}",
                  gate=g.get("id"))
    headline = str(ra.get("action_title") or ra.get("entry_mode_headline") or "").lower()
    if mode in ("full_go", "starter_only") and "no new entries" in headline:
        c.add("headline_vs_entry_mode", "error", f"Headline '{headline}' but entry mode {mode}")
    if mode == "hard_lock" and headline and not any(w in headline for w in ("no new entries", "hold", "wait", "locked", "watch")):
        c.add("headline_vs_entry_mode", "warn", f"Entries locked but headline reads '{headline}'")
    ov = str((d.get("investor_summary") or {}).get("overall_verdict") or "").upper()
    if mode == "hard_lock" and any(ov == w or ov.startswith(w + " ") for w in BUY_WORDS):
        c.add("overall_buy_while_locked", "error", f"Overall verdict {ov} but entries are locked")
    if mode == "hard_lock":
        inv = d.get("investor_summary") or {}
        oh = str((inv.get("one_answer") or {}).get("headline") or "")
        if any(oh.upper().startswith(w) for w in BUY_WORDS) or "buy part now" in oh.lower():
            c.add("headline_buy_while_locked", "error", f"Headline reads '{oh[:80]}' but entries are locked")
        conf = d.get("confidence") if isinstance(d.get("confidence"), dict) else {}
        pfa = str((conf.get("pre_flight") or {}).get("current_action") or "")
        if "deploy" in pfa.lower():
            c.add("staging_deploy_while_locked", "error", f"Staging plan says '{pfa[:80]}' but entries are locked")
        if (inv.get("investor_roadmap") or {}).get("action_today") == "add":
            c.add("roadmap_add_while_locked", "warn", "Investor roadmap says add but entries are locked")


def rule_position_advice(d: dict, c: _Collector, row: dict | None) -> None:
    pa = d.get("position_advice") or {}
    if not pa:
        return
    buy, sell = pa.get("buy") or {}, pa.get("sell") or {}
    shares = _f(pa.get("shares")) or 0.0
    if not pa.get("held") and shares > 0:
        c.add("held_flag_mismatch", "error", f"Not marked held but {shares} shares listed")
    pv, val, w = _f(pa.get("portfolio_value")), _f(pa.get("value")), _f(pa.get("weight_pct"))
    if pv and val is not None and w is not None and abs(100 * val / pv - w) > 0.5:
        c.add("weight_mismatch", "warn", f"Weight {w}% but value/portfolio is {100 * val / pv:.2f}%")
    if (_f(buy.get("shares")) or 0) < 0 or (_f(buy.get("dollars")) or 0) < 0:
        c.add("buy_negative", "error", "Buy shares/dollars negative")
    if not buy.get("allowed") and ((_f(buy.get("shares")) or 0) > 0 or buy.get("tranches")):
        c.add("buy_disallowed_but_sized", "error", "Buy not allowed yet shares/tranches are shown")
    cap, nw = _f(pa.get("cap_pct")), _f(buy.get("new_weight_pct"))
    if buy.get("allowed") and cap and nw and nw > cap + 0.5:
        c.add("buy_exceeds_cap", "error", f"Buy takes weight to {nw}% above the {cap}% cap")
    p = _price(d)
    st = _f(buy.get("stop_used"))
    if buy.get("allowed") and st and p and st >= p:
        c.add("sizing_stop_above_price", "error", f"Sizing stop ${st} at/above price ${p}")
    for opt in sell.get("options") or []:
        q = _f(opt.get("shares"))
        if q is not None and (q < 0 or q > shares + 1e-6):
            c.add("sell_shares_invalid", "error", f"Sell option {q} shares vs {shares} held")
    if not pa.get("held") and sell.get("options"):
        c.add("sell_without_holding", "error", "Sell options shown for a stock you don't hold")


def rule_levels_quality(d: dict, c: _Collector, row: dict | None) -> None:
    p = _price(d)
    for h, hv in _horizons(d).items():
        mode = HORIZON_MODE[h]
        levels = [lv for lv in ((hv.get("entry_zone") or {}).get("levels") or []) if _f(lv.get("price"))]
        prices = [round(_f(lv["price"]), 2) for lv in levels if lv.get("role") == "entry"]
        if len(prices) != len(set(prices)):
            c.add("duplicate_levels", "warn", f"{mode} lists the same add price twice", horizon=h)
        timed = sorted((lv for lv in levels if _f(lv.get("touch_pct")) is not None and p and _f(lv["price"]) <= p),
                       key=lambda lv: -_f(lv["price"]))
        for a, b in zip(timed, timed[1:]):
            if _f(b["touch_pct"]) > _f(a["touch_pct"]) + 5:
                c.add("touch_odds_not_monotonic", "warn",
                      f"{mode}: deeper level ${_f(b['price']):.2f} has higher hit odds ({b['touch_pct']}%) than "
                      f"${_f(a['price']):.2f} ({a['touch_pct']}%)", horizon=h)
                break
        for lv in levels:
            ws, yrs, n = lv.get("window_sessions"), _f(lv.get("touch_history_years")), _f(lv.get("touch_sample_n"))
            if ws is not None and ws != WINDOW_BY_HORIZON[h]:
                c.add("touch_window_mismatch", "warn", f"{mode} level uses {ws}-session window", horizon=h)
            if yrs is not None and not (0 < yrs <= 10.5):
                c.add("touch_history_invalid", "error", f"{mode} touch history {yrs} years", horizon=h)
            if n is not None and n < 120 and lv.get("touch_pct") is not None:
                c.add("touch_sample_small", "info", f"{mode} hit odds from only {int(n)} samples", horizon=h)
            if p and _f(lv["price"]) >= p and (_f(lv.get("touch_pct")) or 100) < 100 and lv.get("role") == "entry" \
                    and h != "long" and lv.get("touch_pct") is not None:
                c.add("touch_odds_at_spot", "info",
                      f"{mode} level ${_f(lv['price']):.2f} is at/above price but shows {lv['touch_pct']}% hit odds",
                      horizon=h)


def rule_stop_target_math(d: dict, c: _Collector, row: dict | None) -> None:
    """Percentages and R:R shown next to stop/target must match the prices."""
    p = _price(d)
    if not p:
        return
    for h, hv in _horizons(d).items():
        mode = HORIZON_MODE[h]
        sl, tg = _f(hv.get("stop_loss")), _f(hv.get("target"))
        slp, tgp, rr = _f(hv.get("stop_loss_pct")), _f(hv.get("target_pct")), _f(hv.get("risk_reward"))
        if sl and slp is not None and abs(_pct(sl, p) - slp) > 1.5:
            c.add("stop_pct_mismatch", "warn", f"{mode} stop {slp}% but ${sl:.2f} vs ${p:.2f} is {_pct(sl, p):.1f}%",
                  horizon=h)
        if tg and tgp is not None and abs(_pct(tg, p) - tgp) > 1.5:
            c.add("target_pct_mismatch", "warn", f"{mode} target {tgp}% but ${tg:.2f} vs ${p:.2f} is {_pct(tg, p):.1f}%",
                  horizon=h)
        if sl and tg and rr and sl < p < tg:
            implied = (tg - p) / (p - sl)
            if abs(implied - rr) > max(0.25, 0.15 * implied):
                c.add("rr_mismatch", "warn", f"{mode} R:R {rr} but stop/target imply {implied:.2f}", horizon=h)
        ez_hi = _f((hv.get("entry_zone") or {}).get("high"))
        fill = min(p, ez_hi) if ez_hi else p  # pullback plans are measured from the band fill
        if sl and sl < fill * 0.5:
            c.add("stop_too_far", "warn", f"{mode} stop ${sl:.2f} is {_pct(sl, fill):.0f}% below entry ${fill:.2f}",
                  horizon=h)
        if tg and h == "short" and tg > p * 1.5:
            c.add("target_too_far", "warn", f"Scout target ${tg:.2f} is {_pct(tg, p):.0f}% above price", horizon=h)


def rule_fair_value(d: dict, c: _Collector, row: dict | None) -> None:
    p = _price(d)
    fv = _f((d.get("investor_summary") or {}).get("fair_value"))
    if fv is None:
        return
    if fv <= 0:
        c.add("fair_value_invalid", "error", f"Fair value ${fv}")
    elif p and (fv > p * 5 or fv < p * 0.2):
        c.add("fair_value_implausible", "warn", f"Fair value ${fv:.2f} vs price ${p:.2f}", fair_value=fv, price=p)
    if row is None:
        return
    lfv = _f(row.get("lt_fair_value_mid"))
    if lfv and fv > 0 and abs(_pct(lfv, fv)) > FV_JUMP_PCT:
        c.add("list_vs_detail_fair_value", "warn", f"Signals list fair value ${lfv:.2f} vs page ${fv:.2f}",
              list=lfv, detail=fv)
    lg = next((g for g in ((row.get("retail_status") or {}).get("gates") or [])
               if isinstance(g, dict) and g.get("id") == "valuation"), None)
    dg = next((g for g in (_retail(d).get("gates") or []) if isinstance(g, dict) and g.get("id") == "valuation"), None)
    if lg and dg and bool(lg.get("pass")) != bool(dg.get("pass")):
        msg = (f"Valuation gate: Signals list {'passes' if lg.get('pass') else 'fails'}, "
               f"page {'passes' if dg.get('pass') else 'fails'}")
        rp = _f(row.get("current_price") or row.get("price") or row.get("close"))
        sev = "error"
        if p and rp and abs(_pct(rp, p)) > GATE_PRICE_GAP_PCT:
            sev, msg = "info", msg + f" (list priced at ${rp:.2f}, page at ${p:.2f})"
        elif all(_near_bar(g.get("detail")) for g in (lg, dg)):
            sev, msg = "info", msg + f" (both within {GATE_BORDER_PTS} pts of the bar)"
        c.add("list_vs_detail_valuation_gate", sev, msg, list=lg.get("detail"), detail=dg.get("detail"))


GATE_PRICE_GAP_PCT = 3.0
GATE_BORDER_PTS = 0.5
_MOS_RE = re.compile(r"([\d.]+)% below .*?(?:vs |need )([\d.]+)%")


def _near_bar(text: object) -> bool:
    """True when a valuation-gate detail's MOS is within GATE_BORDER_PTS of its required MOS."""
    m = _MOS_RE.search(str(text or ""))
    return bool(m) and abs(float(m.group(1)) - float(m.group(2))) <= GATE_BORDER_PTS


FV_JUMP_PCT = 15.0
FV_EPS_CHANGE_PCT = 3.0


def fair_value_inputs(detail: dict) -> dict | None:
    inv = detail.get("investor_summary") or {}
    fv = _f(inv.get("fair_value"))
    if not fv or fv <= 0:
        return None
    meta = inv.get("fair_value_metadata") or {}
    return {"fv": fv, "ttm_eps": _f(meta.get("ttm_eps")), "forward_eps": _f(meta.get("forward_eps")),
            "street": _f(meta.get("street_anchor_usd") or meta.get("fv_street_anchor_usd")),
            "method": str(meta.get("method_used") or "") or None}


def fair_value_jumps(prev: dict, cur: dict) -> list[dict[str, Any]]:
    """Day-over-day fair value moves over FV_JUMP_PCT while reported EPS stayed put."""
    out = []
    for t, c in cur.items():
        p = prev.get(t)
        if not p or not p.get("fv") or not c.get("fv"):
            continue
        move = _pct(c["fv"], p["fv"])
        if abs(move) <= FV_JUMP_PCT:
            continue
        eps_moved = any(
            c.get(k) is not None and p.get(k) and abs(_pct(c[k], p[k])) > FV_EPS_CHANGE_PCT
            for k in ("ttm_eps", "forward_eps")
        )
        if eps_moved:
            continue
        street_moved = bool(c.get("street") and p.get("street")
                            and abs(_pct(c["street"], p["street"])) > FV_EPS_CHANGE_PCT)
        method_moved = bool(c.get("method") and p.get("method") and c["method"] != p["method"])
        msg = f"Fair value ${p['fv']:.2f} -> ${c['fv']:.2f} ({move:+.0f}%) with no EPS change"
        sev = "error"
        if street_moved:
            sev, msg = "info", msg + f"; street target ${p['street']:.2f} -> ${c['street']:.2f}"
        elif method_moved:
            sev, msg = "info", msg + f"; method {p['method']} -> {c['method']}"
        out.append({"ticker": t, "rule": "fair_value_jump", "severity": sev, "message": msg,
                    "values": {"prev": p["fv"], "now": c["fv"], "move_pct": round(move, 1),
                               "street_prev": p.get("street"), "street_now": c.get("street")}})
    return out


def rule_earnings_calendar(d: dict, c: _Collector, row: dict | None, today: date | None = None) -> None:
    today = today or date.today()
    e = d.get("earnings") or {}
    if not isinstance(e, dict) or not e.get("date"):
        return
    try:
        ed = datetime.strptime(str(e["date"])[:10], "%Y-%m-%d").date()
    except ValueError:
        c.add("earnings_date_unparseable", "warn", f"Earnings date {e.get('date')}")
        return
    du = e.get("days_until")
    if isinstance(du, (int, float)) and abs((ed - today).days - int(du)) > 3:
        c.add("earnings_days_mismatch", "warn", f"Earnings {ed} but says {int(du)} days away", date=str(ed), days_until=du)
    if (ed - today).days > 120:
        c.add("earnings_far_out", "info", f"Next earnings {ed} is {(ed - today).days} days away", date=str(ed))


def _audit_loss_scorecard(c: "_Collector", hz: str, sc: Any) -> None:
    """Core principle (docs/signals/SIGNAL_RULES.md): losses small and rare, gains bigger.
    Judge the current model when it has enough calls, else all versions."""
    if not isinstance(sc, dict):
        return
    for scope in ("current", "all"):
        card = sc.get(scope)
        if not isinstance(card, dict):
            continue
        b, e = card.get("buys") or {}, card.get("exits") or {}
        lr, avg, worst = _f(b.get("loss_rate_pct")), _f(b.get("avg_pnl_pct")), _f(b.get("worst_loss_pct"))
        if lr is not None and not (0 <= lr <= 100):
            c.add("loss_scorecard_math", "error", f"{hz}d {scope}: buy loss rate {lr}%")
        if avg is not None and worst is not None and worst > avg + 0.01:
            c.add("loss_scorecard_math", "error", f"{hz}d {scope}: worst loss {worst}% above average {avg}%")
        n_e, n_av, n_mi = e.get("n"), e.get("losses_avoided_n"), e.get("missed_gain_n")
        if all(isinstance(x, int) for x in (n_e, n_av, n_mi)) and n_av + n_mi > n_e:
            c.add("loss_scorecard_math", "error", f"{hz}d {scope}: {n_av}+{n_mi} exits > {n_e}")
    card = next(
        (sc.get(k) for k in ("current", "all")
         if isinstance(sc.get(k), dict) and (sc[k].get("buys_status") not in (None, "too_few")
                                            or sc[k].get("exits_status") not in (None, "too_few"))),
        None,
    )
    if not card:
        return
    scope = "current model" if card is sc.get("current") else "all model versions"
    b, e = card.get("buys") or {}, card.get("exits") or {}
    if card.get("buys_status") == "losing":
        c.add("buy_calls_losing_money", "warn",
              f"{hz}d {scope}: {b.get('n')} buy calls average {b.get('avg_pnl_pct')}% "
              f"(lost on {b.get('loss_rate_pct')}%, worst {b.get('worst_loss_pct')}%)",
              horizon=hz, **{k: b.get(k) for k in ("n", "avg_pnl_pct", "loss_rate_pct", "worst_loss_pct")})
    elif card.get("buys_status") == "weak":
        c.add("buy_losses_bigger_than_gains", "info",
              f"{hz}d {scope}: avg gain {b.get('avg_gain_pct')}% vs avg loss {b.get('avg_loss_pct')}%, "
              f"lost on {b.get('loss_rate_pct')}% of {b.get('n')} buys", horizon=hz)
    if card.get("exits_status") == "costing":
        c.add("exit_calls_costing_money", "warn",
              f"{hz}d {scope}: {e.get('n')} trim/avoid calls missed more gains than drops they avoided "
              f"(net {e.get('net_saved_pct')}% per call)", horizon=hz, n=e.get("n"), net_saved_pct=e.get("net_saved_pct"))


def audit_track_record(tr: dict, ticker: str, today: date | None = None) -> list[dict[str, Any]]:
    """Track tab: HOLD never scored, ADD/TRIM scored by direction, cumulative maths add up."""
    c = _Collector(ticker)
    if not isinstance(tr, dict) or not tr.get("available", True):
        return c.findings
    today = today or date.today()
    calls = tr.get("daily_calls") or []
    dates = [r.get("date") for r in calls if r.get("date")]
    if len(dates) != len(set(dates)):
        c.add("track_duplicate_days", "error", "Track lists the same call date twice")
    for r in calls:
        sig, ret, right = str(r.get("signal") or "").upper(), _f(r.get("return_pct")), r.get("right")
        if "ADD" not in sig and "TRIM" not in sig and sig not in ("REDUCE", "SELL") and right is not None:
            c.add("track_hold_scored", "error", f"{r.get('date')}: {sig or 'HOLD'} call scored as right={right}",
                  date=r.get("date"))
        if ret is not None and right is not None:
            want = ret > 0 if "ADD" in sig else ret < 0
            if bool(right) != want:
                c.add("track_right_wrong_direction", "error",
                      f"{r.get('date')}: {sig} with {ret:+.2f}% marked right={right}", date=r.get("date"))
        cl, nc = _f(r.get("close")), _f(r.get("next_close"))
        if cl and nc and ret is not None and abs(_pct(nc, cl) - ret) > 0.1:
            c.add("track_return_math", "error", f"{r.get('date')}: return {ret}% but closes imply {_pct(nc, cl):.2f}%",
                  date=r.get("date"))
        if r.get("date") and r.get("next_date") and str(r["next_date"]) <= str(r["date"]):
            c.add("track_next_date_order", "error", f"{r.get('date')}: next date {r.get('next_date')} not after it")
        gp, gt = r.get("gates_passed"), r.get("gates_total")
        if isinstance(gp, int) and isinstance(gt, int) and not (0 <= gp <= gt):
            c.add("track_gate_count_invalid", "error", f"{r.get('date')}: {gp}/{gt} gates")
    for hz, st in (tr.get("by_horizon") or {}).items():
        if not isinstance(st, dict):
            continue
        pct, n, obs = _f(st.get("calls_right_pct")), st.get("calls_n"), st.get("n_observations")
        if pct is not None and not (0 <= pct <= 100):
            c.add("track_pct_out_of_range", "error", f"{hz}d calls right {pct}%")
        if isinstance(n, int) and isinstance(obs, int) and n > obs:
            c.add("track_calls_exceed_obs", "error", f"{hz}d: {n} scored calls but {obs} observations")
        if n == 0 and pct is not None:
            c.add("track_pct_without_calls", "error", f"{hz}d shows {pct}% right with no ADD/TRIM calls")
    for hz, sc in (tr.get("loss_scorecard") or {}).items():
        _audit_loss_scorecard(c, hz, sc)
    lm = tr.get("latest_model_daily") or {}
    m, h, s = _f(lm.get("model_cum_pct")), _f(lm.get("hold_cum_pct")), _f(lm.get("spy_cum_pct"))
    mvh, mvs = _f(lm.get("model_vs_hold_pct")), _f(lm.get("model_vs_spy_pct"))
    if m is not None and h is not None and mvh is not None and abs((m - h) - mvh) > 0.1:
        c.add("track_vs_hold_math", "error", f"Model {m}% − hold {h}% ≠ shown {mvh}%")
    if m is not None and s is not None and mvs is not None and abs((m - s) - mvs) > 0.1:
        c.add("track_vs_spy_math", "error", f"Model {m}% − SPY {s}% ≠ shown {mvs}%")
    if lm.get("days_reduced") == 0 and m is not None and h is not None and abs(m - h) > 0.1:
        c.add("track_model_differs_without_trims", "error", f"No reduced days but model {m}% ≠ hold {h}%")
    last = tr.get("eod_date_last")
    if isinstance(last, str) and len(last) >= 10:
        try:
            age = (today - datetime.strptime(last[:10], "%Y-%m-%d").date()).days
            if age > 4:
                c.add("track_stale", "warn", f"Track data last updated {last[:10]} ({age} days ago)", days=age)
        except ValueError:
            pass
    bad_trades = []
    for t in tr.get("daily_trades") or []:
        sig = str(t.get("signal") or "").upper()
        mp, tg, sl = _f(t.get("model_price")), _f(t.get("target")), _f(t.get("stop"))
        if "BUY" in sig and mp and tg and sl and not (sl < mp < tg):
            bad_trades.append(f"{t.get('date')} stop ${sl} / entry ${mp} / target ${tg}")
    if bad_trades:
        c.add("trade_levels_invalid", "warn",
              f"{len(bad_trades)} paper BUY trades have stop ≥ entry or target ≤ entry, e.g. {bad_trades[0]}",
              n=len(bad_trades))
    return c.findings



def rule_display_by_mode(d: dict, c: _Collector, row: dict | None) -> None:
    """Backend display fields the page shows: gate counts match the gates, alert sits at/below price."""
    ra = _retail(d)
    p = _price(d)
    horizons = _horizons(d)
    for mode, disp in (ra.get("display_by_mode") or {}).items():
        if not isinstance(disp, dict):
            continue
        gates = (ra.get("gates_by_mode") or {}).get(mode) or []
        primary = [g for g in gates if isinstance(g, dict) and g.get("id") in ("valuation", "regime", "momentum", "ml")] or gates
        if gates and (disp.get("gates_passed"), disp.get("gates_total")) != (
                sum(1 for g in primary if g.get("pass")), len(primary)):
            c.add("display_gate_count_mismatch", "error",
                  f"{mode} shows {disp.get('gates_passed')}/{disp.get('gates_total')} gates but gates list differs", mode=mode)
        a = _f(disp.get("alert_level"))
        if a is None:
            continue
        if a <= 0:
            c.add("display_alert_invalid", "error", f"{mode} alert ${a} is not a price", mode=mode)
        elif p is not None and a > p * 1.01:
            c.add("display_alert_above_price", "error", f"{mode} alert ${a:.2f} is above price ${p:.2f}", mode=mode, alert=a, price=p)
        max_add = _f(((horizons.get("long") or {}).get("entry_zone") or {}).get("max_add"))
        if mode == "owner" and max_add is not None and a > max_add + 0.02:
            c.add("display_alert_above_max_add", "error", f"Owner alert ${a:.2f} is above max add ${max_add:.2f}",
                  alert=a, max_add=max_add)



LOCKED_ACTION_RE = re.compile(
    r"buy part now|\bdeploy stage|add ok\b|split entry: starter now|\benter now\b|\bpart now\b", re.I
)
_TEXT_SCAN_SKIP = ("analyst", "research", "history", "track", "backtest", "exit", "reassess", "news", "street",
                   "scenario", "alert", "outcome", "said_vs", "learn")


def _walk_action_text(obj: Any, path: str = ""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            ks = str(k)
            if ks.startswith("model_") or any(w in ks.lower() for w in _TEXT_SCAN_SKIP):
                continue
            yield from _walk_action_text(v, f"{path}.{ks}" if path else ks)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_action_text(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        yield path, obj


def rule_locked_text_scan(d: dict, c: _Collector, row: dict | None) -> None:
    """Every user-facing string and verdict field, not a fixed list: a locked ticker must not say buy now anywhere."""
    if _retail(d).get("entry_mode") != "hard_lock":
        return
    scope = {"investor_summary": d.get("investor_summary"), "confidence": d.get("confidence")}
    hits: list[str] = []
    for path, text in _walk_action_text(scope):
        leaf = path.rsplit(".", 1)[-1].split("[")[0].lower()
        if leaf.endswith("verdict") and any(text.upper() == w or text.upper().startswith(w + " ") for w in BUY_WORDS):
            hits.append(f"{path}={text}")
        elif LOCKED_ACTION_RE.search(text):
            hits.append(f"{path}: {text[:70]}")
    if hits:
        c.add("buy_text_while_locked", "error", f"{len(hits)} buy-now line(s) while entries are locked, e.g. {hits[0]}",
              paths=hits[:5])


def rule_list_vs_detail_score(d: dict, c: _Collector, row: dict | None) -> None:
    """The list and the page must show one score, and the list must not call a locked ticker GO-ready."""
    if row is None:
        return
    ls, ds = _f(row.get("score")), _f(d.get("score"))
    if ls is not None and ds is not None and abs(ls - ds) > 1.0:
        c.add("list_vs_detail_score", "warn", f"Signals list score {ls:.1f}, ticker page {ds:.1f}", list=ls, detail=ds)
    if _retail(d).get("entry_mode") == "hard_lock" and str(row.get("readiness_tier") or "").lower() == "go_ready":
        c.add("go_ready_while_locked", "error", "Signals list / Hunter marks it GO-ready but the page locks new entries")


RULES: list[Callable[[dict, _Collector, dict | None], None]] = [
    rule_price_consistency,
    rule_gate_consistency,
    rule_verdict_vs_entry,
    rule_bands,
    rule_display_by_mode,
    rule_stops_targets,
    rule_valuation,
    rule_confidence,
    rule_freshness,
    rule_ranges,
    rule_live_vs_cached,
    rule_entry_state,
    rule_position_advice,
    rule_levels_quality,
    rule_stop_target_math,
    rule_fair_value,
    rule_earnings_calendar,
    rule_locked_text_scan,
    rule_list_vs_detail_score,
]


def audit_served_copy(served: dict, fresh_findings: list[dict], row: dict | None) -> list[dict[str, Any]]:
    """Errors on the saved copy users are served between rebuilds that the fresh build no longer has."""
    if not isinstance(served, dict) or not served.get("served_stale"):
        return []
    seen = {f["rule"] for f in fresh_findings}
    return [{**f, "rule": f"served_copy_{f['rule']}", "message": f"Saved copy users see: {f['message']}"}
            for f in audit_ticker_detail(served, row) if f["severity"] == "error" and f["rule"] not in seen]


def audit_best_setups(report: dict, details: list[dict]) -> list[dict[str, Any]]:
    """Best setups / weekly plan picks must be enterable on the ticker page."""
    modes = {str(d.get("ticker") or "").upper(): _retail(d).get("entry_mode") for d in details if isinstance(d, dict)}
    out = []
    for m, mv in ((report or {}).get("modes") or {}).items():
        for r in (mv or {}).get("picks") or []:
            t = str(r.get("ticker") or "").upper()
            if modes.get(t) == "hard_lock":
                out.append({"ticker": t, "rule": "best_setup_while_locked", "severity": "error",
                            "message": f"Best setups ({m}) lists {t} but its page locks new entries", "values": {"mode": m}})
    return out


def mark_repeats(findings: list[dict], prev: dict | None) -> None:
    """Tag each finding with how many nightly reports in a row have had it (1 = new tonight)."""
    nights = {(f.get("ticker"), f.get("rule")): int(f.get("nights") or 1) for f in (prev or {}).get("findings") or []}
    for f in findings:
        f["nights"] = nights.get((f["ticker"], f["rule"]), 0) + 1


def audit_ticker_detail(detail: dict, list_row: dict | None = None) -> list[dict[str, Any]]:
    ticker = str(detail.get("ticker") or "?").upper()
    c = _Collector(ticker)
    if detail.get("error"):
        c.add("detail_error", "error", f"Ticker page failed: {detail.get('error')}")
        return c.findings
    for rule in RULES:
        try:
            rule(detail, c, list_row)
        except Exception as exc:  # a broken rule must not hide the others
            c.add("rule_crashed", "info", f"{rule.__name__} crashed: {exc}")
    return c.findings


def summarize(findings: Iterable[dict[str, Any]], tickers: list[str]) -> dict[str, Any]:
    findings = list(findings)
    by_rule: dict[str, dict[str, Any]] = {}
    for f in findings:
        r = by_rule.setdefault(f["rule"], {"rule": f["rule"], "severity": f["severity"], "count": 0, "tickers": []})
        r["count"] += 1
        if f["ticker"] not in r["tickers"]:
            r["tickers"].append(f["ticker"])
    sev = {s: sum(1 for f in findings if f["severity"] == s) for s in ("error", "warn", "info")}
    repeat = {s: sum(1 for f in findings if f["severity"] == s and int(f.get("nights") or 1) > 1) for s in ("error", "warn")}
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_tickers": len(tickers),
        "tickers": tickers,
        "counts": sev,
        "repeat_counts": repeat,
        "by_rule": sorted(by_rule.values(), key=lambda r: ({"error": 0, "warn": 1, "info": 2}[r["severity"]], -r["count"])),
        "findings": findings,
    }


# ── runner (in-process, Railway) ─────────────────────────────────────────────

_RUN_LOCK = threading.Lock()
PROGRESS: dict[str, Any] = {"done": 0, "total": 0, "started_at": None}
REPORT_NAME = "ticker_consistency_latest.json"


def _report_path():
    from config_loader import writable_data_path

    return writable_data_path("audit", REPORT_NAME)


def load_latest_report() -> dict | None:
    try:
        p = _report_path()
        return json.loads(p.read_text()) if p.exists() else None
    except Exception:
        logger.exception("audit report read failed")
        return None


def latest_eod_date() -> str | None:
    try:
        from signals.cache import build_eod_snapshot_index

        snaps = build_eod_snapshot_index()
        return str(snaps[0]["date"]) if snaps else None
    except Exception:
        return None


def report_eod_date(report: dict | None) -> str | None:
    if not report:
        return None
    if report.get("eod_date"):
        return str(report["eod_date"])
    try:  # older reports: the ET date the audit finished
        from zoneinfo import ZoneInfo

        return datetime.fromisoformat(str(report["generated_at"])).astimezone(ZoneInfo("America/New_York")).date().isoformat()
    except Exception:
        return None


def audit_missing(report: dict | None, eod: str | None) -> bool:
    done = report_eod_date(report)
    return bool(eod) and (done is None or done < eod)


def catch_up_if_missing() -> bool:
    """After a restart: tonight's EOD snapshot exists but its audit (and Best setups) never finished."""
    if _RUN_LOCK.locked() or not audit_missing(load_latest_report(), latest_eod_date()):
        return False
    logger.info("[ticker-audit] catch-up: audit for latest EOD missing")
    return start_background_audit()


MAX_ALERT_TICKERS = 8


def error_alert_text(report: dict) -> tuple[str, str] | None:
    errs = [f for f in report.get("findings") or [] if f.get("severity") == "error"]
    if not errs:
        return None
    tickers = sorted({str(f.get("ticker")) for f in errs})
    rules: dict[str, int] = {}
    for f in errs:
        rules[f["rule"]] = rules.get(f["rule"], 0) + 1
    top = ", ".join(f"{k} {v}" for k, v in sorted(rules.items(), key=lambda kv: -kv[1])[:3])
    names = ", ".join(tickers[:MAX_ALERT_TICKERS]) + (f" +{len(tickers) - MAX_ALERT_TICKERS} more" if len(tickers) > MAX_ALERT_TICKERS else "")
    rep = [f for f in errs if int(f.get("nights") or 1) > 1]
    tail = f" {len(rep)} unfixed from earlier nights (longest {max(int(f['nights']) for f in rep)} nights)." if rep else ""
    return f"Model audit: {len(errs)} errors on {len(tickers)} tickers", f"{names}. Top: {top}.{tail} See Analysis → Ticker audit."


def publish_error_alert(report: dict) -> bool:
    txt = error_alert_text(report)
    if txt is None or "PYTEST_CURRENT_TEST" in os.environ:
        return False
    title, msg = txt
    day = report.get("eod_date") or date.today().isoformat()
    try:
        from alerts.events import AlertEvent, AlertEventStore
        from config_loader import get_data_root

        AlertEventStore(get_data_root()).append_events([AlertEvent.create(
            ticker="MODEL", alert_type="model_audit", severity="warning", title=title, message=msg,
            payload={"counts": report.get("counts"), "eod_date": day}, dedupe_key=f"model_audit:{day}",
        )])
        from api.routers.push import broadcast_web_push

        broadcast_web_push(title, msg, "/")
        return True
    except Exception:
        logger.exception("[ticker-audit] error alert failed")
        return False


def run_ticker_consistency_audit(tickers: list[str] | None = None, config: dict | None = None) -> dict | None:
    if not _RUN_LOCK.acquire(blocking=False):
        logger.info("[ticker-audit] already running")
        return None
    try:
        from api.ticker_detail import _signal_row_from_dashboard_cache, get_ticker_detail
        from config_loader import load_config

        config = config or load_config()
        eod_date = latest_eod_date()
        rows: dict[str, dict] = {}
        full_universe = tickers is None
        if tickers is None:
            from signals.cache import get_cached_dashboard, get_last_dashboard_snapshot

            for payload in (get_cached_dashboard(), get_last_dashboard_snapshot()):
                if isinstance(payload, dict) and payload.get("signals"):
                    for r in payload["signals"]:
                        if isinstance(r, dict) and r.get("ticker") and not r.get("error"):
                            rows[str(r["ticker"]).upper()] = r
                    break
            tickers = sorted(t for t in rows if not t.endswith("-USD"))
        findings: list[dict[str, Any]] = []
        details: list[dict] = []
        t0 = time.time()
        PROGRESS.update(done=0, total=len(tickers), started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        for t in tickers:
            PROGRESS["done"] += 1
            try:
                served = get_ticker_detail(t, config, allow_stale=True)
            except Exception:
                served = None
            try:
                detail = get_ticker_detail(t, config, allow_stale=False)
            except Exception as exc:
                detail = {"ticker": t, "error": str(exc)[:200]}
            row = rows.get(t) or _signal_row_from_dashboard_cache(t)
            fresh = audit_ticker_detail(detail, row)
            findings.extend(fresh)
            findings.extend(audit_served_copy(served, fresh, row))
            details.append(detail)
            try:
                import asyncio

                from api.routers.dashboard import get_ticker_track_record

                findings.extend(audit_track_record(asyncio.run(get_ticker_track_record(t)), t))
            except Exception as exc:
                findings.append({"ticker": t, "rule": "track_unavailable", "severity": "info",
                                 "message": f"Track check skipped: {str(exc)[:120]}", "values": {}})
        fvs = {str(dt.get("ticker") or "").upper(): fv for dt in details if (fv := fair_value_inputs(dt))}
        prev = load_latest_report() or {}
        findings.extend(fair_value_jumps(prev.get("fair_values") or {}, fvs))
        bs = None
        if full_universe:
            try:
                from signals.best_setups import build_report

                bs = build_report(details)
                findings.extend(audit_best_setups(bs, details))
            except Exception:
                logger.exception("[ticker-audit] best setups check failed")
        mark_repeats(findings, prev if full_universe else None)
        report = summarize(findings, list(tickers))
        report["duration_s"] = round(time.time() - t0, 1)
        report["fair_values"] = fvs if full_universe else {**(prev.get("fair_values") or {}), **fvs}
        report["eod_date"] = eod_date
        p = _report_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(report, default=str))
        (p.parent / f"ticker_consistency_{date.today().isoformat()}.json").write_text(json.dumps(report, default=str))
        logger.info("[ticker-audit] %d tickers, %s in %.0fs", len(tickers), report["counts"], report["duration_s"])
        if full_universe:
            publish_error_alert(report)
        if full_universe:  # a spot-check of a few tickers must not replace the full Best setups list
            try:
                from signals.best_setups import build_report, publish_new_picks, save_report

                bs = bs or build_report(details)
                save_report(bs)
                publish_new_picks(bs)
                from research.alerts import publish_safely

                publish_safely()
            except Exception:
                logger.exception("[ticker-audit] best setups build failed")
        try:
            from signals.model_odds_check import build_model_check, save_model_check

            save_model_check(build_model_check())
        except Exception:
            logger.exception("[ticker-audit] model odds check failed")
        return report
    finally:
        _RUN_LOCK.release()


def start_background_audit(tickers: list[str] | None = None) -> bool:
    if _RUN_LOCK.locked():
        return False
    threading.Thread(target=run_ticker_consistency_audit, kwargs={"tickers": tickers}, daemon=True,
                     name="ticker-consistency-audit").start()
    return True
