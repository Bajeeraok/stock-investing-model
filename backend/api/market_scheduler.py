"""
Weekday ET schedules for pre-market engine + retail dashboard refresh (APScheduler).

Enable: MARKET_SCHEDULER_ON=1 (or true/yes/on)

Pre-market (Mon–Fri ET): 4:00, 6:00, 7:00, 8:00, 8:30, 9:00, 9:15
  → writes pre_market_latest.json under DATA_ROOT

Retail refresh (Mon–Fri ET):
  - Quote tick every DASHBOARD_QUOTE_TICK_MIN (default 5) during regular session (9:30–16:00)
  - Signal warm every DASHBOARD_WARM_INTERVAL_MIN (default 120 on Railway / 60 local) from 8:30–16:00 only
  - Outside that window: serve last post-EOD / last dashboard snapshot (no overnight full recompute)

After-hours earnings (Mon–Fri ET): 4:30 PM and 6:00 PM — only if portfolio∪watchlist has earnings today
  → writes after_hours_latest.json + merges after_hours_earnings into dashboard cache

Timezone: MARKET_SCHEDULER_TZ (default America/New_York)
"""
from __future__ import annotations

import logging
import os
from functools import partial
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from apscheduler.schedulers.background import BackgroundScheduler

logger = logging.getLogger("api.market_scheduler")

_scheduler: BackgroundScheduler | None = None

# Pre-market runs (hour, minute) Eastern, weekdays
PREMARKET_TIMES_ET: tuple[tuple[int, int], ...] = (
    (4, 0),
    (6, 0),
    (7, 0),
    (8, 0),
    (8, 30),
    (9, 0),
    (9, 15),
)


def _dashboard_warm_interval_min() -> int:
    """Minutes between signal warm runs (8:30–16:00 ET weekdays). Env DASHBOARD_WARM_INTERVAL_MIN."""
    raw = (os.environ.get("DASHBOARD_WARM_INTERVAL_MIN") or "").strip()
    if raw:
        try:
            return max(30, min(180, int(raw)))
        except ValueError:
            pass
    # Railway default 2h — full ~100-ticker warm is memory-heavy; quotes still tick separately.
    if os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("RAILWAY_SERVICE_NAME"):
        return 120
    return 60


def _dashboard_quote_tick_min() -> int:
    """Minutes between quote ticks during regular session. Env DASHBOARD_QUOTE_TICK_MIN, default 5."""
    raw = (os.environ.get("DASHBOARD_QUOTE_TICK_MIN") or "").strip()
    if raw:
        try:
            return max(1, min(30, int(raw)))
        except ValueError:
            pass
    return 5


def _scheduler_tz():
    tz_name = (os.environ.get("MARKET_SCHEDULER_TZ") or "America/New_York").strip()
    from zoneinfo import ZoneInfo

    try:
        return ZoneInfo(tz_name)
    except Exception:
        return ZoneInfo("America/New_York")


def _is_signal_warm_window() -> bool:
    """Weekday 8:30–16:00 ET — includes pre-open warm at 8:30."""
    from alerts.market_hours import is_signal_warm_window

    return is_signal_warm_window()


def _run_premarket_job() -> None:
    try:
        from scripts.pre_market_scheduler import run_premarket_snapshot

        result = run_premarket_snapshot(force=False)
        if result is None:
            logger.info("[market-scheduler] pre-market skipped (outside window)")
        else:
            logger.info(
                "[market-scheduler] pre-market ok bias=%s score=%+.3f signals=%d",
                result.get("bias"),
                float(result.get("composite_score") or 0),
                len(result.get("signals") or []),
            )
    except Exception:
        logger.exception("[market-scheduler] pre-market job failed")


def _run_market_pulse_job() -> None:
    try:
        from signals.market_pulse import build_market_pulse

        out = build_market_pulse(log=True)
        logger.info("[market-scheduler] market pulse logged %s phase=%s", out.get("logged_today"), out.get("phase"))
    except Exception:
        logger.exception("[market-scheduler] market pulse job failed")


def _run_day_range_log_job(slot: str) -> None:
    try:
        from config_loader import load_config
        from signals.day_range_log import log_slot

        n = log_slot(slot, load_config())
        logger.info("[market-scheduler] day range snapshot %s: %d tickers", slot, n)
    except Exception:
        logger.exception("[market-scheduler] day range snapshot %s failed", slot)


def _run_earnings_log_job() -> None:
    try:
        from config_loader import load_config
        from signals.earnings_log import log_upcoming

        logger.info("[market-scheduler] earnings forecasts logged: %d", log_upcoming(load_config()))
    except Exception:
        logger.exception("[market-scheduler] earnings forecast log failed")


def _run_earnings_score_job() -> None:
    try:
        from signals.earnings_log import score_pending

        logger.info("[market-scheduler] earnings forecasts scored: %d", score_pending())
    except Exception:
        logger.exception("[market-scheduler] earnings scoring failed")


def _run_day_range_score_job() -> None:
    try:
        from signals.day_range_log import score_pending
        from signals.time_et import now_et

        n = score_pending(now_et().date().isoformat(), include_today=True)
        logger.info("[market-scheduler] day range scored %d snapshots", n)
    except Exception:
        logger.exception("[market-scheduler] day range scoring failed")


def _run_signal_warm_job() -> None:
    if not _is_signal_warm_window():
        logger.info("[market-scheduler] signal warm skipped (outside 8:30–16:00 ET weekday window)")
        return
    try:
        from api.dashboard_job import is_refresh_running, trigger_background_refresh
        from api.dashboard_warm import compute_signal_warm_sync

        if is_refresh_running():
            logger.info("[market-scheduler] signal warm skipped — refresh already running")
            return
        t0 = __import__("time").perf_counter()
        started = trigger_background_refresh(compute_signal_warm_sync)
        if not started:
            logger.info("[market-scheduler] signal warm coalesced — refresh already running")
            return
        logger.info(
            "[market-scheduler] signal warm job started (async, %.0f ms to dispatch)",
            (__import__("time").perf_counter() - t0) * 1000,
        )
    except Exception:
        logger.exception("[market-scheduler] signal warm job failed")


def _run_agent_brief_job() -> None:
    try:
        from config_loader import load_config
        from signals.agent_brief import send_brief

        logger.info("[market-scheduler] agent brief: %s", send_brief(load_config()))
    except Exception:
        logger.exception("[market-scheduler] agent brief failed")


def _run_promising_picks_job() -> None:
    try:
        from signals.promising_picks import run_monthly

        logger.info("[market-scheduler] promising picks: %s", run_monthly())
    except Exception:
        logger.exception("[market-scheduler] promising picks failed")


def _run_quote_tick_job() -> None:
    try:
        from alerts.market_hours import is_us_market_hours

        if not is_us_market_hours():
            return
        t0 = __import__("time").perf_counter()
        from api.dashboard_warm import compute_quote_tick_sync

        result = compute_quote_tick_sync()
        if result is not None:
            logger.info(
                "[market-scheduler] quote tick ok (%.0f ms)",
                (__import__("time").perf_counter() - t0) * 1000,
            )
    except Exception:
        logger.exception("[market-scheduler] quote tick job failed")


def _run_after_hours_earnings_job(slot: str) -> None:
    try:
        from signals.after_hours_earnings import run_after_hours_earnings_snapshot

        result = run_after_hours_earnings_snapshot(slot=slot)
        if result.get("skipped"):
            logger.info(
                "[market-scheduler] after-hours %s skipped (%s)",
                slot,
                result.get("skip_reason", "none"),
            )
        else:
            logger.info(
                "[market-scheduler] after-hours %s ok %d tickers",
                slot,
                len(result.get("items") or []),
            )
    except Exception:
        logger.exception("[market-scheduler] after-hours %s job failed", slot)


def _run_overnight_job() -> None:
    try:
        from signals.overnight_moves import run_overnight_snapshot

        r = run_overnight_snapshot()
        logger.info("[market-scheduler] overnight feed=%s items=%d", r.get("feed_available"), len(r.get("items") or []))
    except Exception:
        logger.exception("[market-scheduler] overnight job failed")


# Earnings-day after-hours quote pass (Mon–Fri ET); skipped when no names report today
AFTER_HOURS_EARNINGS_TIMES_ET: tuple[tuple[str, int, int], ...] = (
    ("430pm", 16, 30),
    ("6pm", 18, 0),
)


def _enabled() -> bool:
    return (os.environ.get("MARKET_SCHEDULER_ON") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def start() -> None:
    global _scheduler
    if not _enabled():
        logger.info(
            "Market scheduler off (set MARKET_SCHEDULER_ON=1 for pre-market + dashboard warm crons)"
        )
        return

    tz = _scheduler_tz()
    tz_name = str(getattr(tz, "key", tz))

    from apscheduler.schedulers.background import BackgroundScheduler

    _scheduler = BackgroundScheduler(timezone=tz)

    for hour, minute in PREMARKET_TIMES_ET:
        _scheduler.add_job(
            _run_premarket_job,
            "cron",
            minute=minute,
            hour=hour,
            day_of_week="mon-fri",
            id=f"premarket_{hour:02d}{minute:02d}",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=900,
        )

    for hour, minute in ((9, 20), (10, 31), (11, 31), (12, 31), (13, 31), (14, 31), (15, 31)):
        _scheduler.add_job(
            _run_market_pulse_job,
            "cron",
            minute=minute,
            hour=hour,
            day_of_week="mon-fri",
            id=f"market_pulse_{hour:02d}{minute:02d}",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=600,
        )

    from signals.day_range_log import SLOTS as DAY_RANGE_SLOTS

    for slot, (hour, minute) in DAY_RANGE_SLOTS.items():
        _scheduler.add_job(
            partial(_run_day_range_log_job, slot),
            "cron",
            minute=minute,
            hour=hour,
            day_of_week="mon-fri",
            id=f"day_range_log_{slot}",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=600,
        )
    _scheduler.add_job(
        _run_agent_brief_job,
        "cron",
        minute=45,
        hour=9,
        day_of_week="mon-fri",
        id="agent_brief",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    _scheduler.add_job(
        _run_promising_picks_job,
        "cron",
        minute=40,
        hour=16,
        day_of_week="mon-fri",
        id="promising_picks",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    _scheduler.add_job(
        _run_day_range_score_job,
        "cron",
        minute=20,
        hour=16,
        day_of_week="mon-fri",
        id="day_range_score",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    _scheduler.add_job(
        _run_earnings_log_job,
        "cron",
        minute=50,
        hour=15,
        day_of_week="mon-fri",
        id="earnings_log",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=600,
    )
    _scheduler.add_job(
        _run_earnings_score_job,
        "cron",
        minute=25,
        hour=16,
        day_of_week="mon-fri",
        id="earnings_score",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )

    warm_step = _dashboard_warm_interval_min()
    quote_step = _dashboard_quote_tick_min()

    _scheduler.add_job(
        _run_signal_warm_job,
        "interval",
        minutes=warm_step,
        id="dashboard_signal_warm",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=1800,
    )

    _scheduler.add_job(
        _run_quote_tick_job,
        "interval",
        minutes=quote_step,
        id="dashboard_quote_tick",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )

    for slot, hour, minute in AFTER_HOURS_EARNINGS_TIMES_ET:
        _scheduler.add_job(
            partial(_run_after_hours_earnings_job, slot),
            "cron",
            minute=minute,
            hour=hour,
            day_of_week="mon-fri",
            id=f"after_hours_{slot}",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=900,
        )

    # Overnight session marks (display + ≥5% heads-up only): Sun–Thu 21:00–23:30, Mon–Fri 00:00–03:30 ET
    for jid, hours, dow in (("overnight_eve", "21-23", "sun,mon,tue,wed,thu"), ("overnight_morn", "0-3", "mon-fri")):
        _scheduler.add_job(
            _run_overnight_job,
            "cron",
            minute="5,35",
            hour=hours,
            day_of_week=dow,
            id=jid,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=600,
        )

    _scheduler.start()
    logger.info(
        "Market scheduler on (%s): pre-market %s; quote tick every %d min (session); "
        "signal warm every %d min (8:30–16:00 ET); after-hours earnings %s ET",
        tz_name,
        ", ".join(f"{h}:{m:02d}" for h, m in PREMARKET_TIMES_ET),
        quote_step,
        warm_step,
        ", ".join(f"{h}:{m:02d}" for _, h, m in AFTER_HOURS_EARNINGS_TIMES_ET),
    )


def shutdown() -> None:
    global _scheduler
    if _scheduler is not None:
        try:
            _scheduler.shutdown(wait=False)
        except Exception:
            logger.exception("Market scheduler shutdown")
        _scheduler = None
