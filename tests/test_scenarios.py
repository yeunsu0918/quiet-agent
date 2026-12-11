import json, os, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def test_demo_passes():
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src") + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    r = subprocess.run([sys.executable, "-m", "quiet_agent.cli", "demo", "--all"],
                       cwd=ROOT, capture_output=True, text=True, timeout=300, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    data = json.loads((ROOT / "scenarios/demo_results.json").read_text())
    assert all(x["pass"] for x in data["results"])
    # 승인 없이는 outbox에 아무것도 쌓이지 않음을 S2/S3로 확인: outbox는 S1/S4a 승인 후 실행이 아니라
    # execute_approved를 부른 적이 없으므로 비어 있어야 한다
    assert list((ROOT / "outbox").glob("*.json")) == []
