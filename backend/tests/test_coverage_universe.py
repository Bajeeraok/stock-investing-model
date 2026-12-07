from config_loader import get_coverage_universe, get_eod_signal_universe, get_nightly_eod_universe, load_config


def test_coverage_adds_current_sp500_to_nightly_only():
    cfg = load_config()
    cov = get_coverage_universe(cfg)
    assert 480 <= len(cov) <= 520
    assert "BRK-B" in cov and "AABA" not in cov
    nightly = get_nightly_eod_universe(cfg)
    base = get_eod_signal_universe(cfg)
    assert nightly[: len(base)] == base and len(nightly) == len(set(nightly))
    assert not get_coverage_universe({**cfg, "coverage_expansion": {"enabled": False}})
