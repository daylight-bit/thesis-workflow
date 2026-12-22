from src.core.quality_severity import classify_severity

def test_hard_safety_issue_cannot_be_downgraded():
    assert classify_severity("financial_source_cards_missing", default="warning") == "hard_block"

def test_fragment_threshold_is_lightweight():
    assert classify_severity("fragmented_paragraph", count=2) == "auto_revise"
    assert classify_severity("fragmented_paragraph", count=5) == "hard_block"
