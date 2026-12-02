"""
ConfidenceEngine — 7-layer signal confluence for Thrive Alpha.

North star: retail investors need calibrated confidence, not just "buy".
They need: why, what could go wrong, how confident the model is, what to watch.

Seven signal layers (each 0-1, missing layers are skipped with weight renormalized):
  1. regime_hmm         — HMM bull-state probability
  2. pattern_technical  — Near-bottom pattern score + composite technical score
  3. lgbm_probability   — LightGBM P(threshold gain), **short horizon only** (not avg of S/M/L)
  4. options_sentiment  — Put/call ratio, IV rank (**contrarian**: high P/C nudges score up as “fear”)
  5. insider_signal     — Net insider buying from SEC Form 4
  6. fundamental_score  — Valuation + quality (from existing FMP data)
  7. nlp_sentiment      — FMP headlines + keyword lexicon (with SEO/low-signal URL + title filters), optional FMP per-article scores; else Alpha Vantage (filtered); else Yahoo Finance headlines + lexicon (no API key). When HMM bear or bull ≥ confidence.extreme_regime_news.certainty_threshold, part of the news layer weight shifts to regime_hmm.

Weights are now ASSET-TYPE-AWARE via the pre-flight classifier:
  - ETF_VOLATILITY (UVXY) → INCOMPATIBLE, returns early
  - ETF_COMMODITY (GLD)   → regime 35%, no insider/fundamentals/news
  - ETF_EQUITY (ARKK/QQQ) → no insider/fundamentals/news
  - EQUITY_ADR (BABA)     → insider disabled, ML+options elevated
  - EQUITY_SPECULATIVE    → options elevated, fundamentals reduced
  - EQUITY_DEFENSIVE (KO) → fundamentals+insider elevated
  - EQUITY_US             → standard 7-layer profile

Hard disqualifiers (override final score):
  - HMM bear probability > 0.80  → configurable mult (see config confidence.regime_blend); eased toward 1.0 to limit stacked leverage
  - Net insider selling > 80%    → ×0.60 (institutional conviction against)

Returns:
  confidence (0-1), component scores dict, labels dict, disqualifiers list,
  risk_factors list, watch_levels dict, pre_flight dict (coherence + playbook)
"""
from __future__ import annotations

import logging
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# Fallback weights (overridden per-asset by the pre-flight classifier)
WEIGHTS: dict[str, float] = {
    "regime_hmm":        0.11,
    "pattern_technical": 0.15,
    "lgbm_probability":  0.18,
    "options_sentiment": 0.14,
    "insider_signal":    0.14,
    "fundamental_score": 0.14,
    "nlp_sentiment":     0.14,
}

# Per-horizon weight profiles — each horizon emphasises different signal layers.
# Short: reactive (pattern + ST ML + options dominate).
# Medium: balanced (regime + MT ML + fundamentals).
# Long: fundamental/insider driven (LT ML + quality layers dominate).
_HORIZON_WEIGHTS: dict[str, dict[str, float]] = {
    "short": {
        "regime_hmm":        0.10,
        "pattern_technical": 0.22,
        "lgbm_probability":  0.28,
        "options_sentiment": 0.20,
        "insider_signal":    0.05,
        "fundamental_score": 0.05,
        "nlp_sentiment":     0.10,
    },
    "medium": {
        "regime_hmm":        0.18,
        "pattern_technical": 0.15,
        "lgbm_probability":  0.22,
        "options_sentiment": 0.12,
        "insider_signal":    0.10,
        "fundamental_score": 0.13,
        "nlp_sentiment":     0.10,
    },
    "long": {
        "regime_hmm":        0.16,
        "pattern_technical": 0.07,
        "lgbm_probability":  0.13,
        "options_sentiment": 0.07,
        "insider_signal":    0.18,
        "fundamental_score": 0.27,
        "nlp_sentiment":     0.12,
    },
}

# Maps pre_flight weight profile keys → engine layer keys
_PF_TO_ENGINE: dict[str, str] = {
    "regime":       "regime_hmm",
    "pattern":      "pattern_technical",
    "ml":           "lgbm_probability",
    "options":      "options_sentiment",
    "insider":      "insider_signal",
    "fundamentals": "fundamental_score",
    "news":         "nlp_sentiment",
}


def _apply_extreme_regime_news_shrink(
    weights: dict[str, float],
    hmm: dict[str, Any],
    config: dict | None,
) -> tuple[dict[str, float], dict[str, Any] | None]:
    """
    When HMM bear or bull probability is very high, reduce the NLP news layer's
    share of the blend and add the freed mass to regime_hmm so keyword headlines
    do not dominate an otherwise extreme regime read.

    ``mode`` (from config): ``fraction`` — multiply news weight by
    ``news_weight_fraction``; ``taper`` — linear taper toward ``news_weight_floor``
    as certainty approaches 100%% (see ``news_weight_cap.compute_news_weight``).
    """
    w = dict(weights)
    cfg = ((config or {}).get("confidence") or {}).get("extreme_regime_news") or {}
    if not cfg.get("enabled", True):
        return w, None

    thresh = float(cfg.get("certainty_threshold", 0.90))
    mode = str(cfg.get("mode", "fraction")).strip().lower()

    bp_f: float | None
    bup_f: float | None
    try:
        bp = hmm.get("bear_probability")
        bp_f = float(bp) if bp is not None else None
    except (TypeError, ValueError):
        bp_f = None
    try:
        bup = hmm.get("bull_probability")
        bup_f = float(bup) if bup is not None else None
    except (TypeError, ValueError):
        bup_f = None

    extreme = (bp_f is not None and bp_f >= thresh) or (bup_f is not None and bup_f >= thresh)
    if not extreme:
        return w, None

    nlp_key = "nlp_sentiment"
    reg_key = "regime_hmm"
    w_news = float(w.get(nlp_key) or 0.0)
    w_reg = float(w.get(reg_key) or 0.0)
    if w_news <= 0:
        return w, None

    if mode == "taper":
        from signals.news_weight_cap import compute_news_weight

        floor = float(cfg.get("news_weight_floor", 0.05))
        w_nlp_new, w_reg_new, reason = compute_news_weight(
            bup_f,
            bp_f,
            news_weight_standard=w_news,
            regime_weight_standard=w_reg,
            certainty_threshold=thresh,
            news_weight_floor=floor,
        )
        if "not certain" in reason:
            return w, None
        if abs(w_nlp_new - w_news) < 1e-9 and abs(w_reg_new - w_reg) < 1e-9:
            return w, None
        w[nlp_key] = w_nlp_new
        w[reg_key] = w_reg_new
        audit: dict[str, Any] = {
            "applied": True,
            "mode": "taper",
            "certainty_threshold": thresh,
            "bear_probability": bp_f,
            "bull_probability": bup_f,
            "news_weight_before": round(w_news, 4),
            "news_weight_after": round(w_nlp_new, 4),
            "regime_weight_before": round(w_reg, 4),
            "regime_weight_after": round(w_reg_new, 4),
            "news_weight_floor": floor,
            "reason": reason,
        }
        return w, audit

    news_keep = float(cfg.get("news_weight_fraction", 0.35))
    news_keep = float(np.clip(news_keep, 0.0, 1.0))

    w_nlp_new = w_news * news_keep
    delta = w_news - w_nlp_new
    w[nlp_key] = w_nlp_new
    w[reg_key] = w_reg + delta

    audit_frac: dict[str, Any] = {
        "applied": True,
        "mode": "fraction",
        "certainty_threshold": thresh,
        "bear_probability": bp_f,
        "bull_probability": bup_f,
        "news_weight_before": round(w_news, 4),
        "news_weight_after": round(w_nlp_new, 4),
        "regime_weight_before": round(w_reg, 4),
        "regime_weight_after": round(w[reg_key], 4),
        "news_weight_fraction_kept": news_keep,
    }
    return w, audit_frac


def _options_asset_narrative(
    *,
    put_call_ratio: float | None,
    asset_type: str | None,
    options_score: float | None,
    config: dict | None = None,
) -> dict[str, Any] | None:
    """
    Asset-aware options narrative so similar P/C values aren't framed inconsistently
    across equities vs commodity ETFs.
    """
    if put_call_ratio is None:
        return None
    at = str(asset_type or "").upper()
    is_commodity_etf = "ETF_COMMODITY" in at
    ocfg = (((config or {}).get("confidence") or {}).get("options_narrative") or {})
    eq_cfg = (ocfg.get("equity") or {}) if isinstance(ocfg, dict) else {}
    cmd_cfg = (ocfg.get("commodity_etf") or {}) if isinstance(ocfg, dict) else {}
    constructive_hi = float(
        cmd_cfg.get("constructive_max", 0.70)
        if is_commodity_etf
        else eq_cfg.get("constructive_max", 0.65)
    )
    complacency_from = float(eq_cfg.get("complacency_from", 0.50))
    weak_score_threshold = float(eq_cfg.get("weak_score_threshold_pct", 45))
    pcr = float(put_call_ratio)
    score_pct = round(float(options_score or 0.0) * 100)

    is_constructive = pcr < constructive_hi
    verdict = "constructive" if is_constructive else "bearish"
    if is_constructive:
        descriptor = "call-heavy, constructive"
        if (not is_commodity_etf) and pcr >= complacency_from:
            descriptor = "call-heavy, constructive but near equity complacency zone"
    else:
        descriptor = "put-heavy, bearish"
    line = (
        f"P/C {pcr:.2f} - {descriptor} "
        f"(threshold for {'commodity_etf' if is_commodity_etf else 'equity'}: {constructive_hi:.2f}; "
        f"options score {score_pct}%)."
    )
    if (not is_commodity_etf) and pcr >= complacency_from:
        line += f" Watch if options score drops below {weak_score_threshold:.0f}%."
    return {
        "pc_ratio": round(pcr, 3),
        "threshold_used": round(constructive_hi, 3),
        "verdict": verdict,
        "display_line": line,
        "secondary_line": None,
    }


# ---------------------------------------------------------------------------
# Main engine
# ---------------------------------------------------------------------------

def _compute_horizon_confidence(
    horizon: str,
    scores: dict[str, float | None],
    ml_horizons: dict | None,
    effective_weights: dict[str, float],
    hmm_data: dict,
    close_s: "pd.Series | None",
    config: dict | None,
) -> float:
    """
    Blend 7-layer scores with horizon-specific weights + the ML probability for that horizon.
    Applies the same HMM bear penalty as the main engine.
    Asset-type zero-weight rules from effective_weights are respected.
    """
    try:
        from signals.alpha.stacker import learned_horizon_weights

        learned = learned_horizon_weights(horizon)
    except Exception:
        learned = None
    hw = dict(learned or _HORIZON_WEIGHTS[horizon])
    for k in list(hw.keys()):
        if effective_weights.get(k, 0) <= 0:
            hw[k] = 0.0

    horizon_scores = dict(scores)
    if ml_horizons is not None:
        h_prob = (ml_horizons.get(horizon) or {}).get("prob")
        if h_prob is not None:
            horizon_scores["lgbm_probability"] = float(h_prob)

    available = {k: v for k, v in horizon_scores.items() if v is not None and hw.get(k, 0) > 0}
    total_w = sum(hw[k] for k in available)
    if total_w == 0:
        return 0.5

    conf = sum(available[k] * hw[k] for k in available) / total_w

    bear_p = float((hmm_data or {}).get("bear_probability") or 0)
    if bear_p > 0.80:
        rb = ((config or {}).get("confidence") or {}).get("regime_blend") or {}
        mult = float(rb.get("bear_penalty_mult", 0.46))
        ease = float(np.clip(float(rb.get("bear_penalty_ease_toward_one", 0.18)), 0.0, 1.0))
        m_use = mult + (1.0 - mult) * ease
        if close_s is not None and len(close_s.dropna()) >= 200:
            c_arr = close_s.dropna()
            if float(c_arr.iloc[-1]) > float(c_arr.rolling(200).mean().iloc[-1]):
                mult_soft = float(rb.get("bear_penalty_mult_above_ma200", 0.76))
                m_use = mult_soft + (1.0 - mult_soft) * ease
        conf *= m_use

    return round(float(np.clip(conf, 0.0, 1.0)), 3)


class ConfidenceEngine:
    """
    Computes a calibrated confidence score (0-1) from all available signal layers.

    Usage:
        engine = ConfidenceEngine()
        result = engine.compute(
            ticker="NVDA",
            df=ohlcv_df,
            composite_score=75.0,
            market_regime="BULL",
            config=app_config,
            vix=18.5,
        )
        # result["confidence"], result["breakdown"], result["action"]
    """

    def __init__(self, weights: dict[str, float] | None = None):
        self.weights = weights or WEIGHTS

    def compute(
        self,
        ticker: str,
        df: pd.DataFrame | None,
        composite_score: float,        # 0-100 from multi_horizon_scores()
        market_regime: str = "NEUTRAL",
        config: dict | None = None,
        vix: float | None = None,
        close: pd.Series | None = None,
        volume: pd.Series | None = None,
        val_score: float | None = None,   # from composite_score output
        qlt_score: float | None = None,   # from composite_score output
    ) -> dict:
        """
        Compute full confidence score. Each layer degrades gracefully to None
        when data is unavailable; weights are renormalized over available layers.
        Asset-type-aware weights are loaded from the pre-flight classifier.
        """
        # ── Pre-flight asset classification ───────────────────────────────
        try:
            from signals.pre_flight import classify_asset as _classify_asset
            classification = _classify_asset(ticker)
        except Exception as _ce:
            logger.debug("Pre-flight classify failed for %s: %s", ticker, _ce)
            classification = None

        # INCOMPATIBLE instruments (UVXY, VXX, VIXY) get blocked immediately
        if classification is not None and not classification.is_scoreable:
            return _incompatible_result(ticker, classification)

        # Build effective weights from asset-type weight profile
        if classification is not None:
            wp = classification.weight_profile
            effective_weights = {
                _PF_TO_ENGINE[pf_key]: getattr(wp, pf_key)
                for pf_key in ("regime", "pattern", "ml", "options", "insider", "fundamentals", "news")
            }
        else:
            effective_weights = dict(self.weights)

        scores:   dict[str, float | None] = {}
        labels:   dict[str, str]          = {}
        details:  dict[str, Any]          = {}

        close_s = close if close is not None else (df["close"] if df is not None and "close" in df.columns else None)
        vol_s   = volume if volume is not None else (df["volume"] if df is not None and "volume" in df.columns else None)

        # ── Layer 1: HMM regime ────────────────────────────────────────────
        if close_s is not None and len(close_s) >= 252:
            from signals.hmm_regime import get_hmm_regime
            # Earnings-aware regime validation (Scenario 5 alignment):
            # within 5 days post-earnings, a sharp selloff can make HMM lag.
            # We compute context cheaply from existing close series + cached earnings date lookup.
            days_since_earnings = None
            post_earnings_return_pct = None
            post_earnings_volume_ratio = None
            most_recent_earnings_date = None
            try:
                from signals.providers import get_most_recent_earnings
                e = get_most_recent_earnings(ticker, config)
                if e and e.get("days_since") is not None and e.get("date"):
                    most_recent_earnings_date = str(e["date"])
                    days_since_earnings = int(e["days_since"])
                    # Approximate post-earnings return since last earnings date.
                    # Uses last close on/before the earnings date as baseline.
                    try:
                        e_dt = pd.Timestamp(str(e["date"]))
                        c = close_s.dropna()
                        idx = c.index
                        if isinstance(idx, pd.DatetimeIndex) and getattr(idx, "tz", None) is not None:
                            c = c.copy()
                            c.index = c.index.tz_localize(None)
                        v = None
                        if vol_s is not None:
                            v = vol_s.dropna()
                            if isinstance(v.index, pd.DatetimeIndex) and getattr(v.index, "tz", None) is not None:
                                v = v.copy()
                                v.index = v.index.tz_localize(None)
                        baseline = c.loc[c.index <= e_dt]
                        if not baseline.empty:
                            base_close = float(baseline.iloc[-1])
                            last_close = float(c.iloc[-1])
                            if base_close > 0:
                                post_earnings_return_pct = (last_close / base_close - 1.0) * 100.0
                        # Volume ratio: first trading day after earnings vs prior 20d avg
                        if v is not None and not v.empty:
                            pre = v.loc[v.index <= e_dt].tail(20)
                            post = v.loc[v.index > e_dt]
                            if not pre.empty and not post.empty:
                                pre_avg = float(pre.mean())
                                post_day = float(post.iloc[0])
                                if pre_avg > 0:
                                    post_earnings_volume_ratio = post_day / pre_avg
                    except Exception:
                        pass
            except Exception:
                pass

            earnings_context = {
                "most_recent_earnings_date": most_recent_earnings_date,
                "days_since_earnings": days_since_earnings,
                "post_earnings_return_pct": round(float(post_earnings_return_pct), 2) if post_earnings_return_pct is not None else None,
                "post_earnings_volume_ratio": round(float(post_earnings_volume_ratio), 2) if post_earnings_volume_ratio is not None else None,
            }

            # Post-earnings transition signal (advisory)
            try:
                from signals.post_earnings_transition import compute_post_earnings_signal
                pe_sig = compute_post_earnings_signal(ticker, config, earnings_context=earnings_context)
                if pe_sig.active:
                    details["post_earnings_transition"] = {
                        "active": True,
                        "beat_or_miss": pe_sig.beat_or_miss,
                        "eps_surprise_pct": pe_sig.eps_surprise_pct,
                        "actual_eps": pe_sig.actual_eps,
                        "estimated_eps": pe_sig.estimated_eps,
                        "earnings_date": pe_sig.earnings_date,
                        "days_since": pe_sig.days_since,
                        "price_reaction_pct": pe_sig.price_reaction_pct,
                        "volume_ratio": pe_sig.volume_ratio,
                        "transition_note": pe_sig.transition_note,
                        "signal_direction": pe_sig.signal_direction,
                    }
            except Exception:
                pass

            hmm = get_hmm_regime(
                ticker,
                close_s,
                vol_s,
                most_recent_earnings_date=most_recent_earnings_date,
                days_since_earnings=days_since_earnings,
                post_earnings_return_pct=post_earnings_return_pct,
                post_earnings_volume_ratio=post_earnings_volume_ratio,
                vix=vix,
            )
            if hmm and not hmm.get("error"):
                scores["regime_hmm"] = hmm["bull_probability"]
                me = hmm.get("momentum_extended")
                if isinstance(me, dict) and me.get("active"):
                    labels["regime_hmm"] = (
                        f"Momentum extended · Bull {hmm['bull_probability']*100:.0f}% / "
                        f"Trans {hmm['transition_probability']*100:.0f}% / "
                        f"Bear {hmm['bear_probability']*100:.0f}% "
                        "(pullback-risk at highs — not structural bear)"
                    )
                else:
                    labels["regime_hmm"] = (
                        f"Bull {hmm['bull_probability']*100:.0f}% / "
                        f"Trans {hmm['transition_probability']*100:.0f}% / "
                        f"Bear {hmm['bear_probability']*100:.0f}%"
                    )
                details["hmm"] = hmm
            else:
                # Fall back to MA-based regime proxy
                bull_p = _regime_to_prob(market_regime)
                scores["regime_hmm"] = bull_p
                labels["regime_hmm"] = f"{market_regime} regime (MA-based fallback)"
                # Keep a minimal HMM payload so the pre-flight playbook can still be earnings-aware.
                details["hmm"] = {
                    "bull_probability": bull_p,
                    "transition_probability": round(max(0.0, 1.0 - bull_p) * 0.6, 3),
                    "bear_probability": round(max(0.0, 1.0 - bull_p) * 0.4, 3),
                    "dominant_state": market_regime if market_regime in ("BULL", "BEAR", "TRANSITION", "STRONG_BULL") else "TRANSITION",
                    "dominant_state_validated": market_regime if market_regime in ("BULL", "BEAR", "TRANSITION", "STRONG_BULL") else "TRANSITION",
                    "ma_conflict": None,
                    "earnings_context": earnings_context,
                    "error": (hmm or {}).get("error") if isinstance(hmm, dict) else "HMM unavailable",
                }
        else:
            scores["regime_hmm"] = _regime_to_prob(market_regime)
            labels["regime_hmm"] = f"{market_regime} (no HMM — insufficient history)"

        # ── Layer 2: Pattern + technical ─────────────────────────────────
        if df is not None and not df.empty:
            from signals.pattern_signals import near_bottom_score
            p_score, p_signals, p_details = near_bottom_score(df, ticker)
            # Blend pattern (40%) with composite technical (60%)
            tech_norm = composite_score / 100.0
            pattern_norm = p_score / 100.0
            blended = 0.40 * pattern_norm + 0.60 * tech_norm
            scores["pattern_technical"] = round(blended, 3)
            labels["pattern_technical"] = (
                f"Pattern {p_score:.0f}/100; technical {composite_score:.0f}/100"
                + (f" — {p_signals[0]}" if p_signals else "")
            )
            # Full plain-English signal list (near-bottom-reversal or bullish-trend-continuation,
            # whichever near_bottom_score judged dominant) — surfaced in ticker detail as the
            # "near bottom / breakout" narrative. Previously discarded here; only the numeric
            # score fed the blend.
            details["pattern"] = {
                "score": p_score,
                "mode": p_details.get("mode"),
                "signals": p_signals,
            }
        else:
            scores["pattern_technical"] = round(composite_score / 100.0, 3)
            labels["pattern_technical"] = f"Technical score {composite_score:.0f}/100 (no OHLCV for pattern)"

        # ── Layer 3: LightGBM probability ────────────────────────────────
        # Catches ImportError (lightgbm not installed) and OSError (libgomp.so.1
        # missing on slim Docker images — fixed by adding libgomp1 to Dockerfile,
        # but we degrade gracefully in the meantime so the engine still runs).
        ml_horizons: dict | None = None
        if df is not None:
            try:
                from signals.ml_models import predict_all_horizons
                from signals.probability_calibration import apply_calibration_to_ml_horizons

                ml_horizons = predict_all_horizons(ticker, df, config=config)
                ml_horizons = apply_calibration_to_ml_horizons(ml_horizons, config)
                try:
                    from signals.model_odds_check import load_model_check, verdict

                    by_model = (load_model_check() or {}).get("by_model") or {}
                    for k, h in (ml_horizons or {}).items():
                        if isinstance(h, dict):
                            h["odds_verdict"] = verdict(((by_model.get(k) or {}).get("current")))
                except Exception:
                    pass
                # Use short-term probability as the layer score
                short = ml_horizons.get("short", {})
                lgbm_prob = short.get("prob")
                if lgbm_prob is not None:
                    ml_adj = float(lgbm_prob)
                    ml_cfg = (config or {}).get("confidence", {}).get("ml_short_horizon", {}) or {}
                    if ml_cfg.get("shrink_neutral_band", True):
                        lo = float(ml_cfg.get("neutral_low", 0.38))
                        hi = float(ml_cfg.get("neutral_high", 0.58))
                        pull = float(ml_cfg.get("neutral_pull_to_50_factor", 0.55))
                        if lo <= ml_adj <= hi:
                            ml_adj = 0.5 + (ml_adj - 0.5) * pull
                            ml_adj = round(float(np.clip(ml_adj, 0.0, 1.0)), 3)
                    scores["lgbm_probability"] = ml_adj
                    thr = short.get("threshold_pct", 5)
                    cal_note = " (calibrated)" if short.get("prob_raw") is not None else ""
                    nb_note = ""
                    if ml_adj != float(lgbm_prob):
                        nb_note = " · neutral-band shrink (mid-range 20d prob pulled toward 50%)"
                    labels["lgbm_probability"] = (
                        f"{ml_adj*100:.0f}% layer score from {lgbm_prob*100:.0f}% raw P({thr}%+ in 20d){cal_note} "
                        f"({short.get('interpretation', '')}) — short-horizon momentum, not full thesis confidence"
                        f"{nb_note}"
                    )
                else:
                    logger.debug("LGBM model not trained for %s — skipping layer", ticker)
            except (ImportError, OSError) as e:
                logger.warning("LightGBM unavailable (%s) — skipping layer for %s", type(e).__name__, ticker)
            except Exception as e:
                logger.warning("LightGBM predict failed for %s: %s — skipping layer", ticker, e)

        # ── Layer 4: Options sentiment ────────────────────────────────────
        # Equity index/ sector ETFs: use VIX proxy (no single-stock options). GLD/SLV have active
        # options — fetch from Tradier so commodity ETF positioning is visible.
        _ETFS_VIX_PROXY = {"SPY", "QQQ", "IWM", "DIA", "VOO", "VTI",
                          "XLE", "XLF", "XLI", "XLB", "XLU", "XLP"}
        if ticker.upper() not in _ETFS_VIX_PROXY:
            from signals.options_signals import fetch_options_signals

            hmm_bear_p: float | None = None
            _hd = details.get("hmm")
            if isinstance(_hd, dict) and _hd.get("bear_probability") is not None:
                try:
                    hmm_bear_p = float(_hd["bear_probability"])
                except (TypeError, ValueError):
                    hmm_bear_p = None
            opt_mode = str((config or {}).get("confidence", {}).get("options_pc_mode") or "auto").lower()
            opts = fetch_options_signals(
                ticker,
                hmm_bear_probability=hmm_bear_p,
                options_pc_mode=opt_mode,
            )
            try:
                # Single source of truth for display: use the same P/C used by options scoring.
                _pc = float(opts.get("pc_ratio")) if opts.get("pc_ratio") is not None else None
            except (TypeError, ValueError):
                _pc = None
            try:
                _os = float(opts.get("options_score")) if opts.get("options_score") is not None else None
            except (TypeError, ValueError):
                _os = None
            _asset_type = (
                classification.asset_type.value
                if classification is not None and getattr(classification, "asset_type", None) is not None
                else None
            )
            _narr = _options_asset_narrative(
                put_call_ratio=_pc,
                asset_type=_asset_type,
                options_score=_os,
                config=config,
            )
            if _narr:
                opts["asset_narrative"] = _narr.get("display_line")
                opts["asset_narrative_meta"] = _narr
            details["options"] = opts
            if not opts.get("error") and opts.get("options_score") is not None:
                scores["options_sentiment"] = opts["options_score"]
                labels["options_sentiment"] = opts.get("asset_narrative") or opts.get("options_label", "options data")
            elif opts.get("error"):
                # Omit layer so weight redistributes — do not inject neutral 0.5 as signal
                labels["options_sentiment"] = (
                    (opts.get("options_label") or "Options data unavailable")
                    + " — layer skipped (weight redistributed)"
                )
        else:
            # ETFs: use VIX as fear proxy if available — honest "estimated" until single-stock options exist
            if vix is not None:
                vix_score = max(0.3, min(0.8, 1.0 - (vix - 15) / 40))
                scores["options_sentiment"] = round(vix_score, 3)
                labels["options_sentiment"] = f"VIX {vix:.1f} proxy (ETF — no single-stock options) (estimated)"

        # ── Layer 5: Insider signal ───────────────────────────────────────
        insider_result = _score_insider(ticker)
        if insider_result is not None:
            scores["insider_signal"] = insider_result["score"]
            labels["insider_signal"] = insider_result["label"]
            details["insider"] = insider_result

        # ── Layer 6: Fundamental score ────────────────────────────────────
        # Priority: (1) FMP key_metrics val+qlt + EPS consensus adjustment
        #           (2) yfinance info fallback
        #           (3) composite score proxy
        analyst_est: dict | None = None
        if config:
            analyst_est = _fetch_analyst_estimates(config, ticker)
            if analyst_est:
                details["analyst_est"] = analyst_est

        # Analyst revision breadth (revisions_30d + est_drift_pct from the
        # quarterly consensus rows) — scored component of the fundamental layer,
        # replacing the old ±5% boolean flag inside earnings_quality.
        rev_breadth: dict | None = None
        if config:
            try:
                from signals.earnings_quality import analyst_revision_breadth

                rev_breadth = analyst_revision_breadth(config, ticker)
            except Exception as e:
                logger.debug("analyst revision breadth: %s", e)
            if rev_breadth:
                details["analyst_revisions"] = rev_breadth

        def _rev_nudge() -> float:
            """±0.05 nudge: breadth 0.5 neutral, rising revisions → positive."""
            if not rev_breadth or rev_breadth.get("breadth_score") is None:
                return 0.0
            return (float(rev_breadth["breadth_score"]) - 0.5) * 0.10

        if val_score is not None and qlt_score is not None:
            fund = round((0.6 * val_score + 0.4 * qlt_score) / 100.0, 3)
            # Analyst certainty nudge: tight consensus boosts confidence slightly;
            # wide disagreement (high dispersion) penalises it.
            if analyst_est and analyst_est.get("certainty") is not None:
                cert = analyst_est["certainty"]           # 0-1
                nudge = (cert - 0.50) * 0.06             # ±0.03 max
                fund = round(float(np.clip(fund + nudge, 0.0, 1.0)), 3)
            fund = round(float(np.clip(fund + _rev_nudge(), 0.0, 1.0)), 3)
            n = analyst_est.get("analyst_count") if analyst_est else None
            disp = analyst_est.get("eps_dispersion") if analyst_est else None
            lbl = f"Valuation {val_score:.0f}/100, Quality {qlt_score:.0f}/100"
            if n:
                lbl += f" · {n} analyst consensus"
            if disp is not None:
                lbl += f" (EPS dispersion {disp*100:.0f}% — {'tight' if disp < 0.15 else 'wide'})"
            if rev_breadth:
                lbl += f" · revisions {rev_breadth['direction']}"
            scores["fundamental_score"] = fund
            labels["fundamental_score"] = lbl

        elif val_score is not None:
            fund = round(val_score / 100.0, 3)
            if analyst_est and analyst_est.get("certainty") is not None:
                cert = analyst_est["certainty"]
                nudge = (cert - 0.50) * 0.04
                fund = round(float(np.clip(fund + nudge, 0.0, 1.0)), 3)
            fund = round(float(np.clip(fund + _rev_nudge(), 0.0, 1.0)), 3)
            scores["fundamental_score"] = fund
            labels["fundamental_score"] = f"Valuation {val_score:.0f}/100 (quality n/a)"

        else:
            # Prefer FMP analyst EPS → forward P/E over yfinance info when available
            fmp_fund = _score_fmp_analyst_fundamentals(analyst_est, close_s)
            if fmp_fund is not None:
                scores["fundamental_score"] = round(
                    float(np.clip(fmp_fund["score"] + _rev_nudge(), 0.0, 1.0)), 3
                )
                labels["fundamental_score"] = fmp_fund["label"] + (
                    f" · revisions {rev_breadth['direction']}" if rev_breadth else ""
                )
            else:
                yf_fund = _score_yfinance_fundamentals(ticker)
                if yf_fund is not None:
                    scores["fundamental_score"] = yf_fund["score"]
                    labels["fundamental_score"] = yf_fund["label"]
                else:
                    scores["fundamental_score"] = round(composite_score / 100.0 * 0.7, 3)
                    labels["fundamental_score"] = "Composite score proxy (no fundamentals data)"

        # ── Short interest (FINRA via yfinance) ───────────────────────────
        # Not a scored layer — feeds risk_factors and disqualifiers.
        # Also stored in details for the pre-flight + price_targets engine.
        si_data = _fetch_short_interest_data(ticker)
        if si_data is not None:
            details["short_interest"] = si_data

        # ── Layer 7: NLP sentiment — FMP stock news (preferred), else Alpha Vantage ─
        # FMP: data.fmp_api_key (Starter). Alpha Vantage: data.alpha_vantage_api_key (free tier).
        # Gracefully skipped when no key or rate limit hit.
        nlp_result = _score_nlp_sentiment(ticker, config)
        if nlp_result is not None:
            scores["nlp_sentiment"] = nlp_result["score"]
            labels["nlp_sentiment"] = nlp_result["label"]
            details["nlp"] = nlp_result
        else:
            labels["nlp_sentiment"] = (
                "News sentiment N/A (no usable headlines from FMP, Alpha Vantage, or Yahoo Finance for this symbol). "
                "Layer weight redistributed to other layers."
            )

        # Structured logging: positive-weight layers with no score (weight redistributed)
        try:
            for layer in effective_weights:
                w = float(effective_weights.get(layer) or 0)
                if w <= 0:
                    continue
                if scores.get(layer) is None:
                    logger.info(
                        "confidence_layer_omitted ticker=%s layer=%s weight=%.4f label=%s",
                        ticker,
                        layer,
                        w,
                        (labels.get(layer) or "")[:220],
                    )
        except Exception:
            pass

        effective_weights, extreme_regime_news_audit = _apply_extreme_regime_news_shrink(
            effective_weights,
            details.get("hmm") or {},
            config,
        )
        if extreme_regime_news_audit:
            details["extreme_regime_news_shrink"] = extreme_regime_news_audit

        # ── Regime validation weight adjustment (Issues 3 & 6) ────────────
        # Adjusts regime_hmm layer weight based on cross-signal consensus and
        # HMM vs MA divergence severity — no I/O, runs inline without blocking.
        _regime_val_inline: dict[str, Any] | None = None
        try:
            from signals.regime_consensus import compute_regime_consensus
            from signals.regime_validation import compute_divergence_severity, WEIGHT_ADJUSTMENTS

            _hmm_d = details.get("hmm") or {}
            _hmm_conflict = _hmm_d.get("conflict_severity")
            if not _hmm_conflict:
                _mc = _hmm_d.get("ma_conflict")
                if isinstance(_mc, dict):
                    _hmm_conflict = _mc.get("conflict_severity")

            # Use whatever MA regime is embedded in HMM data, else fall back to market_regime param
            _ma_reg = _hmm_d.get("ma_regime") or _hmm_d.get("resolved_regime") or market_regime

            _cons = compute_regime_consensus(
                hmm_bull_prob=scores.get("regime_hmm"),
                ma_regime=_ma_reg,
                macro_regime=market_regime,
            )
            _cons_score  = _cons["consensus_score"]
            _cons_dir    = _cons["consensus_direction"]
            _hmm_dir     = (_cons.get("signals") or {}).get("hmm")
            _divergence  = compute_divergence_severity(_hmm_conflict, _cons_score, _cons_dir, _hmm_dir)

            # Simplified gate (no I/O): use consensus + divergence only
            if _divergence == "SEVERE":
                _adj_key = "unvalidated_severe"
            elif _divergence == "MODERATE":
                _adj_key = "unvalidated_moderate"
            elif _cons_score >= 0.80:
                _adj_key = "validated_high_consensus"
            elif _cons_score >= 0.60:
                _adj_key = "validated"
            elif _divergence == "MILD":
                _adj_key = "unvalidated_mild"
            else:
                _adj_key = "unvalidated_new"

            _adj = WEIGHT_ADJUSTMENTS[_adj_key]
            if "regime_hmm" in effective_weights and abs(_adj - 1.0) > 0.005:
                effective_weights = dict(effective_weights)
                effective_weights["regime_hmm"] = round(effective_weights["regime_hmm"] * _adj, 4)

            _regime_val_inline = {
                "consensus_score":              round(_cons_score, 3),
                "consensus_direction":          _cons_dir,
                "divergence_severity":          _divergence,
                "confidence_weight_adjustment": round(_adj, 3),
                "weight_adjustment_key":        _adj_key,
                "signals":                      _cons.get("signals"),
                "dissenting_signals":           _cons.get("dissenting") or [],
            }
            details["regime_validation"] = _regime_val_inline

            # Transitional HMM uncertainty gate:
            # when shift probability is high but direction is unclear, soften regime suppression.
            _hsd = _hmm_d.get("hmm_shift_direction") if isinstance(_hmm_d, dict) else None
            _sp = _hsd.get("shift_probability") if isinstance(_hsd, dict) else None
            _sd = (_hsd.get("shift_direction") or {}) if isinstance(_hsd, dict) else {}
            _dom = str(_sd.get("dominant") or "").strip().lower()
            _bull_shift = _sd.get("bull")
            _bear_shift = _sd.get("bear")
            if (
                _sp is not None
                and float(_sp) >= 0.70
                and (_dom in ("", "uncertain"))
                and "regime_hmm" in effective_weights
            ):
                try:
                    _spread = abs(float(_bull_shift or 0.0) - float(_bear_shift or 0.0))
                except (TypeError, ValueError):
                    _spread = 1.0
                _damp = 0.40 if _spread < 0.20 else 0.65
                effective_weights = dict(effective_weights)
                _before = float(effective_weights["regime_hmm"])
                effective_weights["regime_hmm"] = round(_before * _damp, 4)
                details["regime_transition_dampening"] = {
                    "applied": True,
                    "reason": "high_shift_uncertain_direction",
                    "shift_probability": round(float(_sp), 3),
                    "shift_direction_bull": round(float(_bull_shift or 0.0), 3),
                    "shift_direction_bear": round(float(_bear_shift or 0.0), 3),
                    "direction_spread": round(float(_spread), 3),
                    "regime_weight_before": round(_before, 4),
                    "regime_weight_after": round(float(effective_weights["regime_hmm"]), 4),
                    "dampening_factor": _damp,
                }
        except Exception as _rve:
            logger.debug("Regime validation inline skipped for %s: %s", ticker, _rve)

        # ── Weighted confidence (renormalize over available layers) ────────
        # Respect asset-type zero-weights (e.g. insider=0 for ETFs/ADRs)
        available = {
            k: v for k, v in scores.items()
            if v is not None and effective_weights.get(k, 0) > 0
        }
        total_w = sum(effective_weights[k] for k in available)
        if total_w == 0:
            confidence = 0.5
        else:
            confidence = sum(available[k] * effective_weights[k] for k in available) / total_w

        confidence_blend_only = round(float(confidence), 4)
        # Structured audit: layer blend vs multiplicative gates (HMM bear, insider)
        penalty_audit: dict[str, Any] = {
            "confidence_blend_only": confidence_blend_only,
            "extreme_regime_news_shrink": extreme_regime_news_audit,
            "hmm_bear_penalty": {
                "triggered": False,
                "bear_probability": None,
                "multiplier": 1.0,
                "variant": None,
                "suppressed_pct_if_applied": None,
            },
            "insider_sell_penalty": {"triggered": False, "multiplier": 1.0},
        }

        # ── Hard disqualifiers ─────────────────────────────────────────────
        disqualifiers: list[str] = []

        hmm_data = details.get("hmm", {})
        try:
            _bp = hmm_data.get("bear_probability")
            penalty_audit["hmm_bear_penalty"]["bear_probability"] = float(_bp) if _bp is not None else None
        except (TypeError, ValueError):
            pass

        if hmm_data.get("bear_probability", 0) > 0.80:
            rb = (config or {}).get("confidence", {}).get("regime_blend", {}) or {}
            soften = bool(rb.get("soften_bear_when_above_ma200", True))
            mult_hard = float(rb.get("bear_penalty_mult", 0.46))
            mult_soft = float(rb.get("bear_penalty_mult_above_ma200", 0.76))
            ease = float(np.clip(float(rb.get("bear_penalty_ease_toward_one", 0.18)), 0.0, 1.0))

            def _ease_toward_one(mult: float) -> float:
                m = float(mult)
                return float(m + (1.0 - m) * ease)

            above_ma = False
            if close_s is not None and len(close_s.dropna()) >= 200:
                c_arr = close_s.dropna()
                last_c = float(c_arr.iloc[-1])
                ma200 = float(c_arr.rolling(200).mean().iloc[-1])
                above_ma = last_c > ma200 and not pd.isna(ma200)
            penalty_audit["hmm_bear_penalty"]["triggered"] = True
            penalty_audit["hmm_bear_penalty"]["ease_toward_one"] = ease
            if soften and above_ma:
                m_raw, m_use = mult_soft, _ease_toward_one(mult_soft)
                confidence *= m_use
                penalty_audit["hmm_bear_penalty"]["multiplier_raw"] = m_raw
                penalty_audit["hmm_bear_penalty"]["multiplier"] = m_use
                penalty_audit["hmm_bear_penalty"]["variant"] = "soft_above_ma200"
                penalty_audit["hmm_bear_penalty"]["suppressed_pct_if_applied"] = round((1 - m_use) * 100, 1)
                disqualifiers.append(
                    f"HMM bear probability {hmm_data['bear_probability']*100:.0f}% — "
                    f"confidence suppressed ~{round((1 - m_use) * 100):.0f}% "
                    "(price still above MA200; trend/regime conflict — soft penalty, eased vs raw mult)"
                )
            else:
                m_raw, m_use = mult_hard, _ease_toward_one(mult_hard)
                confidence *= m_use
                penalty_audit["hmm_bear_penalty"]["multiplier_raw"] = m_raw
                penalty_audit["hmm_bear_penalty"]["multiplier"] = m_use
                penalty_audit["hmm_bear_penalty"]["variant"] = "hard"
                penalty_audit["hmm_bear_penalty"]["suppressed_pct_if_applied"] = round((1 - m_use) * 100, 1)
                disqualifiers.append(
                    f"HMM bear probability {hmm_data['bear_probability']*100:.0f}% — "
                    f"deep bear regime — confidence suppressed ~{round((1 - m_use) * 100):.0f}% "
                    "(eased vs raw mult; see confidence.regime_blend in config)"
                )

        insider_data = details.get("insider", {})
        if insider_data.get("sell_ratio", 0) > 0.80:
            confidence *= 0.60
            penalty_audit["insider_sell_penalty"] = {"triggered": True, "multiplier": 0.60}
            disqualifiers.append(
                "Heavy net insider selling (>80% of activity) — "
                "institutional conviction against; confidence suppressed 40%"
            )

        confidence = round(float(np.clip(confidence, 0.0, 1.0)), 3)
        penalty_audit["confidence_final"] = confidence
        try:
            hm = float(penalty_audit["hmm_bear_penalty"].get("multiplier") or 1.0)
            im = float(penalty_audit["insider_sell_penalty"].get("multiplier") or 1.0)
            penalty_audit["combined_multiplier"] = round(hm * im, 4)
        except (TypeError, ValueError):
            penalty_audit["combined_multiplier"] = None

        # ── Per-horizon confidence (7-layer blend, horizon-specific weights + ML prob) ──
        horizon_confidence: dict[str, float] = {}
        if ml_horizons is not None:
            for _hz in ("short", "medium", "long"):
                try:
                    horizon_confidence[_hz] = _compute_horizon_confidence(
                        _hz, scores, ml_horizons, effective_weights,
                        details.get("hmm") or {}, close_s, config,
                    )
                except Exception as _hce:
                    logger.debug("per-horizon confidence failed %s/%s: %s", ticker, _hz, _hce)

        # ── Action label (thresholds from config — aligned with model_rules add/trim) ──
        action = _confidence_to_action(confidence, _confidence_action_thresholds(config))

        # ── Risk factors and watch levels ──────────────────────────────────
        si_data = details.get("short_interest")
        watch_levels = _build_watch_levels(df, composite_score, ticker=ticker)
        risk_factors = _build_risk_factors(
            scores, market_regime, vix, disqualifiers, composite_score,
            watch_levels=watch_levels,
            ticker=ticker,
            config=config,
            short_interest=si_data,
        )

        # ── Pre-flight deep analysis (coherence, playbook, divergence) ─────
        pre_flight_data = _run_pre_flight(
            ticker=ticker,
            classification=classification,
            scores=scores,
            hmm_data=details.get("hmm", {}),
            close_s=close if close is not None else (
                df["close"] if df is not None and "close" in df.columns else None
            ),
            confidence_score=confidence,
            action_verdict=action,
        )

        return {
            "ticker":          ticker,
            "confidence":      confidence,
            "action":          action,
            "vix":             vix,
            # HMM debug payload (includes MA conflict override info)
            "hmm":             details.get("hmm"),
            "options":         details.get("options"),
            "breakdown":       {
                k: {
                    "score":     round(scores.get(k, 0.0), 3) if scores.get(k) is not None else None,
                    "weight":    effective_weights.get(k, self.weights.get(k, 0)),
                    "label":     labels.get(k, "") or ("" if k in available else "N/A — weight redistributed to other layers."),
                    "available": k in available,
                }
                for k in effective_weights
            },
            "ml_horizons":      ml_horizons,
            "disqualifiers":    disqualifiers,
            "risk_factors":     risk_factors,
            "watch_levels":     watch_levels,
            "market_regime":    market_regime,
            "n_layers_active":  len(available),
            # Short interest (FINRA via yfinance) — for UI display + scenario engine
            "short_interest":   details.get("short_interest"),
            # Analyst EPS consensus (FMP) — certainty, dispersion, count
            "analyst_estimates": details.get("analyst_est"),
            # Headlines + score for UI (roadmap / ticker detail transparency)
            "nlp":               details.get("nlp"),
            # Near-bottom-reversal / bullish-trend-continuation plain-English signals
            "pattern":           details.get("pattern"),
            # Blend vs multiplicative penalties (HMM bear gate, insider) — for audits & UI
            "penalty_audit":     penalty_audit,
            # Pre-flight enrichment
            "pre_flight":       pre_flight_data,
            "horizon_confidence": horizon_confidence,
            # Regime validation (inline, no I/O): consensus + divergence severity + weight adj
            "regime_validation": details.get("regime_validation"),
            # Post-earnings transition signal (advisory — beat/miss + direction)
            "post_earnings_transition": details.get("post_earnings_transition"),
        }


# ---------------------------------------------------------------------------
# Convenience wrapper
# ---------------------------------------------------------------------------

def run_confidence(
    ticker: str,
    period: str = "2y",
    market_regime: str = "NEUTRAL",
    config: dict | None = None,
    vix: float | None = None,
    close: pd.Series | None = None,
    df: pd.DataFrame | None = None,
) -> dict:
    """
    Fetch all required data and run ConfidenceEngine in one call.
    Suitable for API routes and scripting.
    Pass `close` / `df` when already loaded (e.g. ticker detail) to skip duplicate OHLCV fetches.
    """
    from signals.fetcher import fetch_ohlcv_dataframe, fetch_ohlcv_safe
    from signals.indicators import multi_horizon_scores

    if df is None:
        df = fetch_ohlcv_dataframe(ticker, period)
    if close is None:
        if df is not None and not df.empty and "close" in df.columns:
            close = df["close"]
        else:
            close = fetch_ohlcv_safe(ticker, period)

    # GAP B fix: fetch live VIX when not supplied by caller (standalone /api/confidence route).
    # This enables: ETF options VIX proxy, VIX risk factor, and VIX multiplier on composite score.
    if vix is None:
        try:
            import yfinance as _yf
            _vd = _yf.download("^VIX", period="5d", progress=False, threads=False, auto_adjust=True)
            if _vd is not None and not _vd.empty:
                _vc = _vd.get("Close") if hasattr(_vd, "get") else _vd["Close"]
                if _vc is not None:
                    _vals = _vc.dropna()
                    if len(_vals) > 0:
                        vix = round(float(_vals.iloc[-1]), 2)
        except Exception:
            pass

    composite_score = 50.0
    val_score = qlt_score = None
    if close is not None:
        # GAP A fix: pass ticker + config so _valuation_score/_quality_score can call FMP.
        # Without ticker+config, val_score/qlt_score are always None → Layer 6 falls back.
        sig = multi_horizon_scores(
            close,
            market_regime=market_regime,
            vix=vix,
            ticker=ticker,
            config=config,
        )
        composite_score = float(sig.get("composite_buy") or 50)
        val_score = sig.get("val_score")
        qlt_score = sig.get("qlt_score")

    engine = ConfidenceEngine()
    return engine.compute(
        ticker=ticker,
        df=df,
        composite_score=composite_score,
        market_regime=market_regime,
        config=config,
        vix=vix,
        close=close,
        val_score=val_score,
        qlt_score=qlt_score,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _regime_to_prob(regime: str) -> float:
    """Map MA-based regime string to bull probability proxy."""
    return {
        "STRONG_BULL": 0.90, "BULL": 0.75, "NEUTRAL": 0.50,
        "TRANSITION":  0.45, "BEAR": 0.25, "STRONG_BEAR": 0.10,
    }.get(regime, 0.50)


def _score_insider(ticker: str) -> dict | None:
    """
    Score insider activity from edgar_insider.py output.
    Returns score 0-1 (1 = strong net buying), or None if unavailable.
    """
    try:
        from signals.edgar_insider import run_insider_flow
        result = run_insider_flow([ticker], days_lookback=180)
        activities = result.get("ticker_activities", [])
        ticker_act = next((a for a in activities if a["ticker"] == ticker), None)
        if ticker_act is None:
            return None

        buys  = int(ticker_act.get("buys_shares", 0) or 0)
        sells = int(ticker_act.get("sells_shares", 0) or 0)
        total = buys + sells
        if total == 0:
            return {"score": 0.5, "label": "No insider activity (180d)", "sell_ratio": 0.0}

        buy_ratio  = buys / total
        sell_ratio = sells / total

        # Score: strong buying → 0.9, neutral → 0.5, strong selling → 0.1
        score = 0.1 + 0.8 * buy_ratio

        label = (
            f"Net buying {buy_ratio*100:.0f}% of activity ({buys:,} shares bought)" if buy_ratio > 0.6 else
            f"Net selling {sell_ratio*100:.0f}% of activity ({sells:,} shares sold)" if sell_ratio > 0.6 else
            f"Mixed insider activity ({buys:,} bought, {sells:,} sold)"
        )

        return {"score": round(score, 3), "label": label, "sell_ratio": sell_ratio}
    except Exception as exc:
        logger.debug("Insider signal failed for %s: %s", ticker, exc)
        return None


def _fetch_analyst_estimates(config: dict, ticker: str) -> dict | None:
    """
    Call FMP fetch_analyst_estimates and return normalised dict, or None on any failure.
    Cached implicitly by FMP function (no caching here — called once per request).
    """
    try:
        from signals.fmp_client import fetch_analyst_estimates, get_api_key
        if not get_api_key(config):
            return None
        est, err = fetch_analyst_estimates(config, ticker)
        if err or est is None:
            logger.debug("FMP analyst estimates for %s: %s", ticker, err)
            return None
        return est if isinstance(est, dict) else None
    except Exception as exc:
        logger.debug("_fetch_analyst_estimates %s: %s", ticker, exc)
        return None


def _score_fmp_analyst_fundamentals(
    analyst_est: dict | None, close_s: "pd.Series | None"
) -> dict | None:
    """
    Derive a fundamental score from FMP analyst EPS consensus when FMP
    key_metrics (val_score) is unavailable.

    Uses:
      - Forward P/E = current price / eps_avg
      - Analyst certainty score (tight consensus = quality signal)
    """
    if analyst_est is None:
        return None
    eps_avg = analyst_est.get("eps_avg") or analyst_est.get("eps_fwd")
    if eps_avg is None or eps_avg <= 0:
        return None

    # Current price from close series
    price = None
    if close_s is not None and len(close_s) > 0:
        try:
            price = float(close_s.iloc[-1])
        except Exception:
            pass
    if not price or price <= 0:
        return None

    fwd_pe = price / eps_avg
    # P/E scoring same rubric as _score_yfinance_fundamentals
    if fwd_pe <= 0:    pe_s = 0.30
    elif fwd_pe < 12:  pe_s = 0.85
    elif fwd_pe <= 20: pe_s = 0.75
    elif fwd_pe <= 30: pe_s = 0.55
    elif fwd_pe <= 45: pe_s = 0.35
    else:              pe_s = 0.20

    # Certainty nudge: tight consensus boosts the score
    certainty = analyst_est.get("certainty")
    cert_nudge = 0.0
    if certainty is not None:
        cert_nudge = (certainty - 0.5) * 0.08    # ±0.04 max

    score = round(float(np.clip(pe_s + cert_nudge, 0.0, 1.0)), 3)

    n = analyst_est.get("analyst_count")
    disp = analyst_est.get("eps_dispersion")
    label_parts = [f"FMP analyst P/E {fwd_pe:.1f} (EPS avg ${eps_avg:.2f})"]
    if n:
        label_parts.append(f"{n} analysts")
    if disp is not None:
        label_parts.append(f"dispersion {disp*100:.0f}% — {'tight' if disp < 0.15 else 'wide'}")
    return {"score": score, "label": " · ".join(label_parts)}


def _fetch_short_interest_data(ticker: str) -> dict | None:
    """
    Thin wrapper around short_interest.fetch_short_interest() with error guard.
    Returns None for ETFs / instruments where yfinance doesn't carry SI data.
    """
    try:
        from signals.short_interest import fetch_short_interest
        return fetch_short_interest(ticker)
    except Exception as exc:
        logger.debug("Short interest fetch failed for %s: %s", ticker, exc)
        return None


# High-PE growth names: if yfinance returns suspiciously low P/E (e.g. 17 for NVDA),
# recompute from price/trailingEps to avoid split/stale errors driving fundamentals score.
_HIGH_PE_GROWTH_FUND = frozenset(
    {"NVDA", "AVGO", "META", "AMD", "TSLA", "CRM", "NOW", "SNOW", "PLTR", "NET", "DDOG", "MDB", "CRWD", "PANW"}
)


def _score_yfinance_fundamentals(ticker: str) -> dict | None:
    """
    Pull basic fundamentals from yfinance Ticker.info (free, no key required).
    Returns score 0-1 + label, or None if data unavailable.

    Scoring rubric (each component 0-1, averaged):
      pe_score   — forward P/E vs sector-neutral baseline (15-30 = fair, < 15 = cheap, > 40 = expensive)
      margin_score — profit margin (>15% = healthy, <5% = weak, negative = stressed)
      growth_score — revenue/earnings growth (>20% = strong, <0% = declining)
      debt_score  — debt/equity (<0.5 = low, >2.0 = high for non-financials)
    """
    try:
        import yfinance as yf
        info = yf.Ticker(ticker).info
        if not isinstance(info, dict) or not info:
            return None

        components: list[float] = []
        parts: list[str] = []

        # P/E: prefer TTM for display; sanity-check for high-PE growth (e.g. NVDA 35–40x, not 17.3)
        fpe = info.get("trailingPE") or info.get("forwardPE")
        pe_label = "TTM P/E"
        if fpe is not None:
            try:
                fpe = float(fpe)
                ticker_upper = ticker.upper().split(".")[0]
                if (
                    fpe > 0
                    and fpe < 22
                    and ticker_upper in _HIGH_PE_GROWTH_FUND
                ):
                    price = info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose")
                    trailing_eps = info.get("trailingEps")
                    if price is not None and trailing_eps is not None and float(trailing_eps) > 0:
                        ttm_recomputed = float(price) / float(trailing_eps)
                        if 25 <= ttm_recomputed <= 100:
                            fpe = ttm_recomputed
                            pe_label = "TTM P/E"
                if fpe <= 0:
                    pe_s = 0.3    # negative earnings = stressed
                elif fpe < 12:
                    pe_s = 0.85   # cheap
                elif fpe <= 20:
                    pe_s = 0.75   # fair
                elif fpe <= 30:
                    pe_s = 0.55   # premium
                elif fpe <= 45:
                    pe_s = 0.35   # expensive
                else:
                    pe_s = 0.20   # very expensive
                components.append(pe_s)
                parts.append(f"{pe_label} {fpe:.1f}")
            except (TypeError, ValueError):
                pass

        # Profit margin
        margin = info.get("profitMargins")
        if margin is not None:
            try:
                m = float(margin)
                if m >= 0.20:    margin_s = 0.90
                elif m >= 0.10:  margin_s = 0.70
                elif m >= 0.03:  margin_s = 0.50
                elif m >= 0.0:   margin_s = 0.35
                else:            margin_s = 0.15   # loss-making
                components.append(margin_s)
                parts.append(f"Margin {m*100:.1f}%")
            except (TypeError, ValueError):
                pass

        # Revenue growth (YoY)
        growth = info.get("revenueGrowth") or info.get("earningsGrowth")
        if growth is not None:
            try:
                g = float(growth)
                if g >= 0.30:    growth_s = 0.90
                elif g >= 0.15:  growth_s = 0.75
                elif g >= 0.05:  growth_s = 0.60
                elif g >= 0.0:   growth_s = 0.45
                else:            growth_s = 0.20   # revenue declining
                components.append(growth_s)
                parts.append(f"Growth {g*100:.0f}%")
            except (TypeError, ValueError):
                pass

        # Debt/equity
        de = info.get("debtToEquity")
        if de is not None:
            try:
                d = float(de) / 100.0   # yfinance returns % form
                if d <= 0.3:    debt_s = 0.90
                elif d <= 0.8:  debt_s = 0.70
                elif d <= 1.5:  debt_s = 0.50
                elif d <= 3.0:  debt_s = 0.30
                else:           debt_s = 0.15
                components.append(debt_s)
                parts.append(f"D/E {d:.1f}x")
            except (TypeError, ValueError):
                pass

        if not components:
            return None

        score  = round(float(np.mean(components)), 3)
        label  = "yfinance fundamentals: " + ", ".join(parts)
        return {"score": score, "label": label}
    except Exception as exc:
        logger.debug("yfinance fundamentals for %s: %s", ticker, exc)
        return None


def _sanitize_fmp_request_error(err: str | None, max_len: int = 120) -> str | None:
    """Short, single-line hint for UI when FMP news fails (no secrets in fmp_client errors)."""
    if not err:
        return None
    s = " ".join(str(err).split())
    if len(s) > max_len:
        s = s[: max_len - 3] + "..."
    return s


def _nlp_pack_sentiment_summary(
    summary: dict,
    source: str,
    note: str = "",
    *,
    fmp_request_error: str | None = None,
) -> dict | None:
    """Map raw [-1,1] to layer score [0,1]. Returns None if no raw score."""
    raw_score = summary.get("sentiment_score_avg")
    if raw_score is None:
        return None
    raw_f = float(raw_score)
    score = round(float(np.clip((raw_f + 1.0) / 2.0, 0.0, 1.0)), 3)
    headline_count = int(summary.get("headline_count", 0))
    sentiment_label = summary.get("sentiment_label", "Neutral")
    method = summary.get("sentiment_method", "")
    method_note = ""
    if method == "keyword":
        method_note = " · keyword lexicon"
    elif method == "keyword_commodity":
        method_note = " · commodity phrase lexicon"
    elif method == "fmp_field":
        method_note = " · FMP article scores"
    elif method == "yfinance":
        method_note = " · Yahoo Finance headlines"
    label = f"News {sentiment_label} ({headline_count} headlines · {source}{method_note}{note})"
    out: dict = {
        "score": score,
        "label": label,
        "raw_score": raw_f,
        "headline_count": headline_count,
        "sentiment_label": sentiment_label,
        "headlines": summary.get("headlines", [])[:10],
        "source": source,
        "method": method or None,
    }
    if fmp_request_error:
        out["fmp_request_error"] = fmp_request_error
    if summary.get("catalyst"):
        out["catalyst"] = summary["catalyst"]
    return out


def _yfinance_news_summary(ticker: str) -> dict | None:
    """
    Free path: Yahoo Finance ticker.news (no API key). Same keyword lexicon as FMP when scores missing.
    Returns a summary dict compatible with _nlp_pack_sentiment_summary, or None.
    """
    if not ticker:
        return None
    try:
        import yfinance as yf
    except ImportError:
        return None
    try:
        sym = (ticker or "").upper().split("-")[0].strip()
        if not sym:
            return None
        t = yf.Ticker(sym)
        news = getattr(t, "news", None) or []
        if not isinstance(news, list) or not news:
            return None
        raw_items: list[dict] = []
        for n in news[:15]:
            if not isinstance(n, dict):
                continue
            title = (n.get("title") or "")[:500]
            if not title.strip():
                continue
            summ = (n.get("summary") or n.get("description") or "")[:2000]
            link = (n.get("link") or n.get("url") or "") or ""
            raw_items.append({"title": title, "text": summ, "url": link})
        if not raw_items:
            return None
        from signals.news_keyword_sentiment import aggregate_keyword_sentiment

        kw_avg, n_h, kw_hit, _kw_method = aggregate_keyword_sentiment(raw_items, ticker=sym)
        headlines = [
            {"title": (it.get("title") or "")[:120], "score": None, "label": "Neutral", "url": it.get("url") or None}
            for it in raw_items[:10]
        ]
        if kw_hit and kw_avg is not None:
            label = "Bullish" if kw_avg > 0.15 else "Bearish" if kw_avg < -0.15 else "Neutral"
            _m = _kw_method if _kw_method == "keyword_commodity" else "keyword"
            return {
                "ticker": sym,
                "sentiment_score_avg": round(float(kw_avg), 4),
                "sentiment_label": label,
                "sentiment_method": _m,
                "headline_count": n_h,
                "headlines": headlines,
            }
        # Headlines present but no lexicon hit — neutral 0.0 so layer still shows copy + headlines
        return {
            "ticker": sym,
            "sentiment_score_avg": 0.0,
            "sentiment_label": "Neutral",
            "sentiment_method": "yfinance",
            "headline_count": len(raw_items),
            "headlines": headlines,
        }
    except Exception as exc:
        logger.debug("yfinance news NLP for %s: %s", ticker, exc)
        return None


def _score_nlp_sentiment(ticker: str, config: dict | None) -> dict | None:
    """
    News sentiment: FMP (headlines + optional API fields + keyword lexicon), then Alpha Vantage,
    then Yahoo Finance headlines + lexicon (no API key).
    Raw scores are -1..+1 from vendors/lexicon; mapped to 0..1 for the layer.
    """
    if not config:
        return None
    use_yf = (config.get("data") or {}).get("use_yfinance_news_fallback", True)
    try:
        from signals.alpha_vantage_client import fetch_news_sentiment, get_api_key as get_av_key
        from signals.fmp_client import fetch_stock_news, get_api_key as get_fmp_key

        # 1) FMP when configured
        if get_fmp_key(config):
            summary, err = fetch_stock_news(config, ticker, limit=10)
            if not err and summary is not None:
                packed = _nlp_pack_sentiment_summary(summary, "FMP")
                if packed is not None:
                    return packed
            # No usable FMP sentiment, or request error — try AV before giving up
            fmp_note = " (FMP request failed)" if err else " (FMP had no sentiment score)"
            fmp_err_safe = _sanitize_fmp_request_error(err) if err else None
            if get_av_key(config):
                s2, e2 = fetch_news_sentiment(config, ticker, limit=10)
                if not e2 and s2 is not None and s2.get("sentiment_score_avg") is not None:
                    p2 = _nlp_pack_sentiment_summary(
                        s2, "Alpha Vantage", note=fmp_note, fmp_request_error=fmp_err_safe
                    )
                    if p2 is not None:
                        return p2
            if use_yf:
                yf_sum = _yfinance_news_summary(ticker)
                if yf_sum is not None:
                    p3 = _nlp_pack_sentiment_summary(
                        yf_sum, "Yahoo Finance", note=fmp_note, fmp_request_error=fmp_err_safe
                    )
                    if p3 is not None:
                        return p3
            logger.debug("News sentiment N/A for %s after FMP (+ optional AV + yfinance)", ticker)
            return None

        # 2) Alpha Vantage only (no FMP key)
        if get_av_key(config):
            summary, err = fetch_news_sentiment(config, ticker, limit=10)
            if not err and summary is not None and summary.get("sentiment_score_avg") is not None:
                return _nlp_pack_sentiment_summary(summary, "Alpha Vantage")
            if use_yf:
                yf_sum = _yfinance_news_summary(ticker)
                if yf_sum is not None:
                    p3 = _nlp_pack_sentiment_summary(yf_sum, "Yahoo Finance", note=" (Alpha Vantage unavailable)")
                    if p3 is not None:
                        return p3
            return None

        # 3) No paid keys — Yahoo Finance only
        if use_yf:
            yf_sum = _yfinance_news_summary(ticker)
            if yf_sum is not None:
                return _nlp_pack_sentiment_summary(yf_sum, "Yahoo Finance")
        return None
    except Exception as exc:
        logger.debug("NLP sentiment failed for %s: %s", ticker, exc)
        return None


def news_score_for_row(ticker: str, config: dict | None) -> dict | None:
    """Compact news-layer reading saved on nightly rows so the layer can be tested forward (logging only)."""
    r = _score_nlp_sentiment(ticker, config)
    if not r or r.get("score") is None:
        return None
    return {
        "score": round(float(r["score"]), 3),
        "raw": round(float(r["raw_score"]), 3) if r.get("raw_score") is not None else None,
        "n": r.get("headline_count"),
        "source": r.get("source"),
        "method": r.get("method"),
    }


def _confidence_action_thresholds(config: dict | None) -> dict[str, float]:
    raw = ((config or {}).get("confidence") or {}).get("action_thresholds") or {}
    mr = (config or {}).get("model_rules") or {}
    buy = raw.get("buy")
    if buy is None and mr.get("add_min_confidence") is not None:
        try:
            buy = float(mr["add_min_confidence"]) / 100.0
        except (TypeError, ValueError):
            buy = None
    red = raw.get("reduce")
    if red is None and mr.get("trim_max_confidence") is not None:
        try:
            red = float(mr["trim_max_confidence"]) / 100.0
        except (TypeError, ValueError):
            red = None
    return {
        "strong_buy": float(raw.get("strong_buy", 0.80)),
        "buy": float(buy if buy is not None else 0.70),
        "hold": float(raw.get("hold", 0.45)),
        "reduce": float(red if red is not None else 0.30),
    }


def _confidence_to_action(confidence: float, thresholds: dict[str, float] | None = None) -> str:
    t = thresholds or {"strong_buy": 0.80, "buy": 0.70, "hold": 0.45, "reduce": 0.30}
    if confidence >= t["strong_buy"]:
        return "STRONG BUY"
    if confidence >= t["buy"]:
        return "BUY"
    if confidence >= t["reduce"]:
        # Score-based trimming trailed buy-and-hold on the same stock (10y backtest), so a
        # middling-to-low blend reads HOLD / WATCH; AVOID only blocks new buys, it is not a sell.
        return "HOLD / WATCH"
    return "AVOID"


def _build_risk_factors(
    scores: dict,
    market_regime: str,
    vix: float | None,
    disqualifiers: list[str],
    composite_score: float,
    watch_levels: dict | None = None,
    ticker: str = "",
    config: dict | None = None,
    short_interest: dict | None = None,
) -> list[str]:
    risks = list(disqualifiers)
    wl = watch_levels or {}
    cfg = config or {}
    if market_regime in ("BEAR", "STRONG_BEAR"):
        risks.append(f"Macro regime is {market_regime} — counter-trend trades carry elevated risk")
    if vix is not None and vix > 28:
        risks.append(f"VIX {vix:.1f} — extreme volatility, size down and widen stops")
    if composite_score < 40:
        risks.append("Technical score weak — no momentum confirmation yet")
    # Ticker-specific structural risk: proximity to thesis floor (invalidation level).
    try:
        price = wl.get("current_price")
        thesis_floor = wl.get("invalidation_below")
        if price is not None and thesis_floor is not None and float(price) > 0:
            floor_buffer = (float(price) - float(thesis_floor)) / float(price)
            if floor_buffer < 0.15:
                risks.append(
                    f"Only {floor_buffer:.0%} above thesis floor (${float(thesis_floor):.2f}). "
                    "If that level breaks, treat it as thesis invalidation and exit rather than averaging down."
                )
    except Exception:
        pass
    # Earnings-event risk for single names with near-term catalysts.
    if ticker:
        try:
            from signals.providers import get_next_earnings
            nxt = get_next_earnings(ticker, cfg)
            days_until = nxt.get("days_until") if isinstance(nxt, dict) else None
            if days_until is not None and int(days_until) <= 21:
                risks.append(
                    f"Earnings in about {int(days_until)} days — regime and ML signals can reprice sharply "
                    "after the event. If adding, use smaller size into earnings."
                )
        except Exception:
            pass
    hmm_val = scores.get("regime_hmm")
    if hmm_val is not None and hmm_val < 0.40:
        risks.append("HMM assigns <40% probability to bull state — regime is uncertain")
    lgbm_val = scores.get("lgbm_probability")
    if lgbm_val is not None and lgbm_val < 0.35:
        risks.append(f"ML model gives only {lgbm_val*100:.0f}% short-term probability — weak near-term signal")
    # Short interest risk factors (FINRA via yfinance)
    if short_interest is not None:
        try:
            from signals.short_interest import short_interest_risk_factors
            si_risks = short_interest_risk_factors(short_interest)
            risks.extend(si_risks)
        except Exception:
            pass
    return risks


def _build_watch_levels(df: pd.DataFrame | None, composite_score: float, ticker: str = "") -> dict:
    """Key price levels to watch for thesis invalidation."""
    if df is None or "close" not in df.columns or df.empty:
        return {}
    from signals.structural_invalidation import structural_invalidation_below

    close = df["close"].dropna()
    price = float(close.iloc[-1])
    ma50  = float(close.rolling(50, min_periods=20).mean().iloc[-1])
    ma200 = float(close.rolling(200, min_periods=60).mean().iloc[-1])
    low_52w = float(close.rolling(252, min_periods=60).min().iloc[-1])
    inv_below = structural_invalidation_below(ma200, low_52w, fallback=low_52w * 0.97)
    note = (
        "Invalidation reference: max(MA200×0.97, 52w-low×0.97) when both exist — deep 52w tails alone "
        "can mis-state structural risk when spot is far above the low. MA50/MA200 are live supports to watch."
    )
    return {
        "current_price":     round(price, 2),
        "invalidation_below": round(inv_below, 2),
        "key_support_ma50":   round(ma50, 2),
        "key_support_ma200":  round(ma200, 2),
        "note": note,
    }


def _incompatible_result(ticker: str, classification: Any) -> dict:
    """Return a blocked result for instruments like UVXY that cannot be scored."""
    flags = [f.to_dict() for f in classification.flags] if classification else []
    return {
        "ticker":          ticker,
        "confidence":      None,
        "action":          "INCOMPATIBLE",
        "breakdown":       {},
        "nlp":             None,
        "ml_horizons":     None,
        "disqualifiers":   ["Standard equity model not applicable for this instrument type."],
        "risk_factors":    ["Volatility ETFs behave inversely to equity market — do not use standard signals."],
        "watch_levels":    {},
        "market_regime":   "N/A",
        "n_layers_active": 0,
        "penalty_audit": None,
        "pre_flight": {
            "is_scoreable":      False,
            "asset_type":        classification.asset_type.value if classification else "UNKNOWN",
            "asset_name":        classification.name if classification else ticker,
            "weight_label":      classification.weight_profile.label if classification else "",
            "flags":             flags,
            "coherence":         None,
            "transition_bonus":  None,
            "rsi_direction":     None,
            "divergence":        None,
            "regime_transition": None,
            "playbook":          [],
            "current_mode":      "INCOMPATIBLE",
            "current_action":    "Standard equity model not applicable for this instrument type.",
            "position_size":     "0%",
            "reassess_guidance": None,
        },
    }


def _run_pre_flight(
    ticker: str,
    classification: Any,
    scores: dict,
    hmm_data: dict,
    close_s: pd.Series | None,
    *,
    confidence_score: float | None = None,
    action_verdict: str | None = None,
) -> dict:
    """
    Run the full pre-flight signal fusion engine and return a serialisable dict.
    Gracefully returns minimal data if the engine fails.
    """
    base: dict = {
        "is_scoreable":      True,
        "asset_type":        None,
        "asset_name":        ticker,
        "weight_label":      "",
        "flags":             [],
        "coherence":         None,
        "transition_bonus":  None,
        "rsi_direction":     None,
        "divergence":        None,
        "regime_transition": None,
        "playbook":          [],
        "current_mode":      None,
        "current_action":    None,
        "position_size":     None,
        "reassess_guidance": None,
    }

    if classification is not None:
        base["asset_type"]   = classification.asset_type.value
        base["asset_name"]   = classification.name
        base["weight_label"] = classification.weight_profile.label
        base["flags"]        = [f.to_dict() for f in classification.flags]

    try:
        from signals.pre_flight import run_full_engine, SignalInput

        # Convert 0-1 engine scores to 0-100 for SignalInput
        def _to_100(v: float | None) -> float | None:
            return round(v * 100, 1) if v is not None else None

        # RSI current / previous from price series (last value and 5 bars ago)
        rsi_current  = None
        rsi_previous = None
        if close_s is not None and len(close_s) >= 20:
            try:
                import ta
                rsi_series = ta.momentum.RSIIndicator(close_s).rsi()
                rsi_current  = float(rsi_series.iloc[-1]) if not np.isnan(rsi_series.iloc[-1]) else None
                rsi_previous = float(rsi_series.iloc[-6]) if len(rsi_series) > 6 and not np.isnan(rsi_series.iloc[-6]) else rsi_current
            except Exception:
                pass

        sig_input = SignalInput(
            ticker=ticker,
            hmm_bull_prob=_to_100(hmm_data.get("bull_probability")) or 0.0,
            hmm_transition_prob=_to_100(hmm_data.get("transition_probability")) or 0.0,
            hmm_bear_prob=_to_100(hmm_data.get("bear_probability")) or 0.0,
            pattern_score=_to_100(scores.get("pattern_technical")),
            ml_probability=_to_100(scores.get("lgbm_probability")),
            options_sentiment=_to_100(scores.get("options_sentiment")),
            insider_activity=_to_100(scores.get("insider_signal")),
            fundamentals=_to_100(scores.get("fundamental_score")),
            rsi_current=rsi_current,
            rsi_previous=rsi_previous,
            earnings_date=(hmm_data.get("earnings_context") or {}).get("most_recent_earnings_date"),
            days_since_earnings=(hmm_data.get("earnings_context") or {}).get("days_since_earnings"),
            post_earnings_return_pct=(hmm_data.get("earnings_context") or {}).get("post_earnings_return_pct"),
            post_earnings_volume_ratio=(hmm_data.get("earnings_context") or {}).get("post_earnings_volume_ratio"),
        )

        result = run_full_engine(sig_input)
        rd = result.to_dict()

        base.update({
            "coherence":         rd.get("coherence"),
            "transition_bonus":  rd.get("transition_bonus"),
            "rsi_direction":     rd.get("rsi_signal"),
            "divergence":        rd.get("divergence"),
            "regime_transition": rd.get("regime_transition"),
            "playbook":          rd.get("playbook", []),
            "current_mode":      rd.get("current_mode"),
            "current_action":    rd.get("current_action"),
            "position_size":     rd.get("summary", {}).get("position_size"),
        })
        _orig_rt = base.get("regime_transition")
        _rt_merge: dict = {**_orig_rt} if isinstance(_orig_rt, dict) else {}
        tn = hmm_data.get("transition_next") if isinstance(hmm_data, dict) else None
        hsd = hmm_data.get("hmm_shift_direction") if isinstance(hmm_data, dict) else None
        if isinstance(tn, dict) and tn:
            _rt_merge["hmm_next_step"] = tn
        if isinstance(hsd, dict) and hsd:
            _rt_merge["hmm_shift_direction"] = hsd
        if _rt_merge:
            base["regime_transition"] = _rt_merge

        # Signal-first reassess line (avoids framing tail / 52w floors as “reassess above $X”)
        try:
            from signals.reassess_level import compute_reassess_level

            def _map_action_to_reassess_verdict(act: str | None) -> str:
                a = (act or "").upper()
                if a.startswith("STRONG BUY") or a.strip() == "BUY":
                    return "BUY"
                if "REDUCE" in a:
                    return "REDUCE"
                if "HOLD" in a or "WATCH" in a:
                    return "WATCH"
                if "AVOID" in a:
                    return "WAIT"
                return "WATCH"

            cs = close_s.dropna() if close_s is not None else None
            if cs is not None and len(cs) >= 20:
                spot = float(cs.iloc[-1])
                ma50 = float(cs.rolling(50, min_periods=20).mean().iloc[-1])
                ma200 = (
                    float(cs.rolling(200, min_periods=60).mean().iloc[-1])
                    if len(cs) >= 200
                    else ma50
                )
                hi52 = (
                    float(cs.rolling(252, min_periods=60).max().iloc[-1])
                    if len(cs) >= 60
                    else float(cs.max())
                )
                lo52 = (
                    float(cs.rolling(252, min_periods=60).min().iloc[-1])
                    if len(cs) >= 60
                    else float(cs.min())
                )
                pt = scores.get("pattern_technical")
                pattern_pct = round(float(pt) * 100, 1) if pt is not None else None
                rg = compute_reassess_level(
                    current_price=spot,
                    verdict=_map_action_to_reassess_verdict(action_verdict),
                    confidence_score=float(confidence_score) if confidence_score is not None else 0.0,
                    ml_probability=scores.get("lgbm_probability"),
                    pattern_score=pattern_pct,
                    hmm_bull_prob=hmm_data.get("bull_probability"),
                    ma50=ma50,
                    ma200=ma200,
                    week52_high=hi52,
                    week52_low=lo52,
                )
                base["reassess_guidance"] = rg.to_dict()
        except Exception as exc:
            logger.debug("reassess_guidance skipped for %s: %s", ticker, exc)

        # Surface tension when bull is high but shift probability is also high
        rt = base.get("regime_transition")
        bull_p = hmm_data.get("bull_probability") or 0
        if rt and bull_p >= 0.8:
            shift_p = rt.get("shift_probability") if isinstance(rt, dict) else getattr(rt, "shift_probability", None)
            if shift_p is not None and float(shift_p) >= 40:
                days = (rt.get("days_estimate") if isinstance(rt, dict) else getattr(rt, "days_estimate", None)) or "5–10 days"
                base["regime_tension_note"] = (
                    f"Regime is bull ({bull_p*100:.0f}%) but {shift_p}% chance of shift in {days}. "
                    "Not necessarily wrong — regimes can flip quickly; consider position size."
                )
    except Exception as exc:
        logger.debug("Pre-flight engine failed for %s: %s", ticker, exc)

    return base
