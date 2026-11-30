from signals import confidence_engine as ce


def test_news_score_for_row_compacts(monkeypatch):
    monkeypatch.setattr(ce, "_score_nlp_sentiment", lambda t, c: {
        "score": 0.6234, "raw_score": 0.24678, "headline_count": 7, "source": "FMP",
        "method": "keyword", "headlines": ["x"] * 7, "label": "long label",
    })
    assert ce.news_score_for_row("NVDA", {}) == {"score": 0.623, "raw": 0.247, "n": 7, "source": "FMP", "method": "keyword"}


def test_news_score_for_row_none(monkeypatch):
    monkeypatch.setattr(ce, "_score_nlp_sentiment", lambda t, c: None)
    assert ce.news_score_for_row("NVDA", {}) is None
