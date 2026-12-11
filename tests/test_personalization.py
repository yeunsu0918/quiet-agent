import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def test_s5_table_differs():
    data = json.loads((ROOT / "scenarios/demo_results.json").read_text())
    s5 = next(x for x in data["results"] if x["scenario"] == "S5")
    assert s5["decision"] == "strict=1 relaxed=2"
    assert s5["table"][0]["ev_s5b_deadline_10d"] == "SILENT"
    assert s5["table"][1]["ev_s5b_deadline_10d"] == "INTERVENE"
