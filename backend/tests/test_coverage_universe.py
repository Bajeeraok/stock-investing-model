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


def test_coverage_falls_back_to_image_seed_when_volume_hides_data(tmp_path, monkeypatch):
    import config_loader

    seed = tmp_path / "seed" / "universe"
    seed.mkdir(parents=True)
    (seed / "sp500_membership.csv").write_text("ticker,start_date,end_date\nAAPL,2000-01-01,\nOLD,2000-01-01,2010-01-01\n")
    monkeypatch.setattr(config_loader, "ROOT", tmp_path)
    cfg = {"coverage_expansion": {"enabled": True, "membership_file": "data/universe/sp500_membership.csv"}}
    assert get_coverage_universe(cfg) == ["AAPL"]
