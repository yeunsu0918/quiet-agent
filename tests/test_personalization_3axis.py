import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def test_personalization_3axis_file():
    data = json.loads((ROOT / "scenarios/personalization_3axis.json").read_text())
    # threshold
    assert data["threshold"]["strict"]["ev_s5b_deadline_10d"] == "SILENT"
    assert data["threshold"]["relaxed"]["ev_s5b_deadline_10d"] == "INTERVENE"
    # tone: 첫 줄이 달라진다
    assert data["tone_first_line"]["formal"] != data["tone_first_line"]["casual"]
    assert "안녕하세요" in data["tone_first_line"]["casual"]
    # budget: 80,000원 제안은 한도 50,000원에서는 안 하고 100,000원에서는 한다
    assert data["budget_80000_proposal"]["budget_limit=50000"] == "SILENT"
    assert data["budget_80000_proposal"]["budget_limit=100000"] == "INTERVENE"

def test_ablation_file():
    data = json.loads((ROOT / "scenarios/ablation.json").read_text())
    assert data["n"] == 12
    assert data["gate"]["false_positives"] == 0
    assert data["gate"]["missed"] == 0
    assert data["baseline_no_gate_llm_only_subject"]["false_positives"] >= 5
    assert data["baseline_no_gate_llm_only_subject"]["missed"] >= 1
