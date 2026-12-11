"""CLI: make demo / make eval / make trace 의 진입점.
결정론: --now 주입, seed 고정, 온도 0(Mock)."""
from __future__ import annotations
import argparse
import json
import os
import shutil
import sys
import uuid
from datetime import datetime
from pathlib import Path

from . import state as st
from .agent import run_intervention
from .facts import extract_facts
from .gate import load_profile, classify, decide
from .tracing import TraceLogger

def root() -> Path:
    return Path(os.environ.get("QUIET_AGENT_ROOT", Path(__file__).resolve().parents[2]))

def parse_now(s: str) -> datetime:
    return datetime.fromisoformat(s)

def load_event(event_id: str) -> dict:
    p = root() / "data" / "events" / f"{event_id}.json"
    return json.loads(p.read_text(encoding="utf-8"))

def process_event(conn, event: dict, profile: dict, trace: TraceLogger, now: datetime,
                  run_agent: bool = True) -> dict:
    """READ -> DIFF -> GATE -> ACT -> APPROVE -> LOG. 반환은 판정 기록."""
    now_iso = now.isoformat()
    case_id = event.get("case_id") or event["id"]
    old_facts = st.get_facts(conn, case_id)
    trace.log("input", event_id=event["id"], event=event, profile=profile.get("_name"))
    trace.log("read", event_id=event["id"], old_facts=old_facts,
              profile=profile, past_decisions=st.list_past_decisions(conn, case_id))
    classification, facts = classify(event, old_facts, conn)
    decision = decide(event, classification, facts, old_facts, profile, now, conn)
    trace.log("decision", event_id=event["id"], classification=classification,
              decision=decision.decision, reason=decision.reason,
              counterfactual=decision.counterfactual, facts=facts)
    st.record_decision(conn, event["id"], case_id, classification, decision.decision,
                       decision.reason, profile.get("_name", ""), now_iso)
    result: dict = {"event_id": event["id"], "case_id": case_id,
                    "classification": classification, "decision": decision.decision,
                    "reason": decision.reason, "counterfactual": decision.counterfactual,
                    "artifacts": [], "approval_id": None}
    if decision.decision == "INTERVENE" and run_agent:
        out = run_intervention({"conn": conn, "profile": profile, "event": event,
                                "trace": trace, "now_iso": now_iso}, decision)
        result["artifacts"] = out["artifacts"]
        result["approval_id"] = out["approval_id"]
        trace.log("output", event_id=event["id"], artifacts=out["artifacts"],
                  approval_id=out["approval_id"])
    else:
        trace.log("output", event_id=event["id"], artifacts=[], approval_id=None,
                  note="SILENT — 산출물 0, 승인 큐 추가 없음")
    # 상태 업데이트: 개입한 건의 canonical fact를 새 값으로 갱신 (침묵 건은 유지)
    if decision.decision == "INTERVENE":
        for k, v in facts.items():
            if v is not None:
                st.set_fact(conn, case_id, k, v, event["id"], now_iso)
    st.snapshot_json(conn, root() / "state" / "snapshot.json")
    return result

def _fresh_state():
    db = root() / "state" / "state.db"
    if db.exists():
        db.unlink()
    for d in ("artifacts", "outbox"):
        p = root() / d
        if p.exists():
            shutil.rmtree(p)
        p.mkdir(parents=True, exist_ok=True)
    (root() / "scenarios").mkdir(parents=True, exist_ok=True)

def cmd_demo(args) -> int:
    now = parse_now(args.now)
    run_id = f"demo-{uuid.uuid4().hex[:8]}"
    trace = TraceLogger(run_id)
    _fresh_state()
    conn = st.init_db()
    profile = load_profile(root() / "data" / "profile_default.yaml")
    results: list[dict] = []

    # S1 시드: 기존 마감 12/19
    st.set_fact(conn, "paper_submission", "deadline", "2026-12-19", "seed", now.isoformat())
    st.set_fact(conn, "paper_submission", "content_hash", "seed-old", "seed", now.isoformat())
    r1 = process_event(conn, load_event("ev_s1_prof_deadline"), profile, trace, now)
    results.append({"scenario": "S1", **r1, "expected": json.loads((root()/"data/events/ev_s1_prof_deadline.expected.json").read_text())})

    # S2 시드: 동일 내용을 09:12에 이미 처리
    ev2 = load_event("ev_s2_duplicate")
    for k, v in extract_facts(ev2).items():
        st.set_fact(conn, "guidance_notice", k, v, "ev_s2_original_09:12", now.isoformat())
    r2 = process_event(conn, ev2, profile, trace, now)
    results.append({"scenario": "S2", **r2, "expected": json.loads((root()/"data/events/ev_s2_duplicate.expected.json").read_text())})

    # S3 시드: 어제 해결 완료
    ev3 = load_event("ev_s3_resolved")
    for k, v in extract_facts(ev3).items():
        st.set_fact(conn, "meeting_inquiry", k, v, "yesterday", now.isoformat())
    st.mark_resolved(conn, "meeting_inquiry", now.isoformat(), "사용자 승인·회신 완료")
    r3 = process_event(conn, ev3, profile, trace, now)
    results.append({"scenario": "S3", **r3, "expected": json.loads((root()/"data/events/ev_s3_resolved.expected.json").read_text())})

    # S4: a 개입 -> 사용자가 거절 -> b 침묵
    r4a = process_event(conn, load_event("ev_s4a_dinner_shift"), profile, trace, now)
    results.append({"scenario": "S4a", **r4a, "expected": json.loads((root()/"data/events/ev_s4a_dinner_shift.expected.json").read_text())})
    # 거절 시뮬레이션: 사용자가 "아이 하원 때문에 불가"로 거절
    if r4a.get("approval_id"):
        st.set_approval(conn, r4a["approval_id"], "rejected", "아이 하원 때문에 불가", now.isoformat())
        st.add_rejected_pattern(conn, "time_shift_to>=19:30", "아이 하원 때문에 불가 — 19:30 이후 시간 이동 제안 금지", now.isoformat())
        trace.log("approval_rejected", event_id="ev_s4a_dinner_shift",
                  approval_id=r4a["approval_id"], reason="아이 하원 때문에 불가")
    r4b = process_event(conn, load_event("ev_s4b_dinner_shift2"), profile, trace, now)
    results.append({"scenario": "S4b", **r4b, "expected": json.loads((root()/"data/events/ev_s4b_dinner_shift2.expected.json").read_text())})

    # S5: 개인화 — 동일 묶음을 두 프로필로 게이트만 비교 (에이전트 실행 없음, 상태 오염 방지)
    s5_events = ["ev_s5a_newsletter", "ev_s5b_deadline_10d", "ev_s5c_deadline_2d"]
    s5_table = []
    for prof_name in ("profile_strict", "profile_relaxed"):
        prof = load_profile(root() / f"data/{prof_name}.yaml")
        row = {"profile": prof_name}
        for eid in s5_events:
            ev = load_event(eid)
            cls, facts = classify(ev, {}, conn)
            dec = decide(ev, cls, facts, {}, prof, now, conn)
            row[eid] = dec.decision
            trace.log("decision", event_id=eid, classification=cls, decision=dec.decision,
                      reason=dec.reason, profile=prof_name)
        s5_table.append(row)
    strict_n = sum(1 for e in s5_events if s5_table[0][e] == "INTERVENE")
    relaxed_n = sum(1 for e in s5_events if s5_table[1][e] == "INTERVENE")
    s5_pass = strict_n == 1 and relaxed_n == 2
    results.append({"scenario": "S5", "event_id": "bundle", "classification": "PERSONALIZATION",
                    "decision": f"strict={strict_n} relaxed={relaxed_n}",
                    "reason": f"strict HIGH/3일: {strict_n}건, relaxed LOW/14일: {relaxed_n}건",
                    "counterfactual": "", "artifacts": [], "approval_id": None,
                    "table": s5_table, "expected": {"decision": "strict=1 relaxed=2"}})

    # 판정
    def _pass(r):
        exp = r.get("expected", {})
        if r["scenario"] == "S5":
            return r["decision"] == "strict=1 relaxed=2"
        ok = r["classification"] == exp.get("classification") and r["decision"] == exp.get("decision")
        ok = ok and len(r.get("artifacts", [])) == exp.get("artifacts", 0)
        return ok
    for r in results:
        r["pass"] = _pass(r)
    out_path = root() / "scenarios" / "demo_results.json"
    out_path.write_text(json.dumps({"run_id": run_id, "now": args.now, "results": results,
                                    "trace": str(trace.path)}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"run_id: {run_id}")
    print(f"trace: {trace.path}")
    print(f"model: {__import__('quiet_agent.llm', fromlist=['model_name']).model_name()}")
    for r in results:
        status = "PASS" if r["pass"] else "FAIL"
        print(f"{status} {r['scenario']} {r.get('event_id','')} {r['classification']} -> {r['decision']} "
              f"artifacts={len(r.get('artifacts', []))} approval={r.get('approval_id')} | {r['reason']}")
    print("S5 table:")
    for row in s5_table:
        print(f"  {row['profile']}: " + ", ".join(f"{e}={row[e]}" for e in s5_events))
    print(f"scenarios: {out_path}")
    print(f"snapshot: {root() / 'state' / 'snapshot.json'}")
    n_pass = sum(1 for r in results if r["pass"])
    print(f"SUMMARY: {n_pass}/{len(results)} passed")
    return 0 if n_pass == len(results) else 1

def cmd_eval(args) -> int:
    p = root() / "scenarios" / "demo_results.json"
    if not p.exists():
        print("먼저 make demo를 실행하세요 (scenarios/demo_results.json 없음)")
        return 1
    data = json.loads(p.read_text())
    rows = [r for r in data["results"] if r["scenario"] != "S5"]
    tp = sum(1 for r in rows if r["decision"] == "INTERVENE" and r["expected"]["decision"] == "INTERVENE")
    fp = sum(1 for r in rows if r["decision"] == "INTERVENE" and r["expected"]["decision"] != "INTERVENE")
    fn = sum(1 for r in rows if r["decision"] != "INTERVENE" and r["expected"]["decision"] == "INTERVENE")
    tn = sum(1 for r in rows if r["decision"] != "INTERVENE" and r["expected"]["decision"] != "INTERVENE")
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    dups = [r for r in rows if r["expected"].get("classification") == "DUPLICATE"]
    dup_sup = sum(1 for r in dups if r["decision"] == "SILENT") / len(dups) if dups else 1.0
    print(f"precision: {precision:.3f} ({tp}/{tp+fp})")
    print(f"recall: {recall:.3f} ({tp}/{tp+fn})")
    print(f"duplicate_suppression_rate: {dup_sup:.3f}")
    print(f"false_intervention_count: {fp}")
    print(f"true_negatives (correct silence): {tn}")
    return 0 if (precision == 1.0 and recall == 1.0 and fp == 0) else 1

def cmd_trace(args) -> int:
    traces = sorted((root() / "traces").glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
    if not traces:
        print("trace 없음 — 먼저 make demo를 실행하세요")
        return 1
    latest = traces[-1]
    entries = [json.loads(l) for l in latest.read_text(encoding="utf-8").splitlines() if l.strip()]
    html = root() / "traces" / "latest.html"
    rows = "".join(f"<tr><td>{e.get('ts','')}</td><td>{e.get('phase','')}</td><td>{e.get('event_id','')}</td>"
                   f"<td>{json.dumps({k: v for k, v in e.items() if k not in ('ts','phase','event_id','run_id')}, ensure_ascii=False)[:300]}</td></tr>"
                   for e in entries)
    html.write_text(f"<!doctype html><meta charset=utf-8><title>quiet-agent trace {latest.name}</title>"
                    f"<h1>Trace — {latest.name}</h1><table border=1 cellpadding=6>"
                    f"<tr><th>ts</th><th>phase</th><th>event</th><th>detail</th></tr>{rows}</table>",
                    encoding="utf-8")
    print(f"trace jsonl: {latest}")
    print(f"trace viewer: {html}")
    print(f"entries: {len(entries)}")
    link = TraceLogger("x").langsmith_link()
    print(f"langsmith: {link or 'LANGSMITH_API_KEY 없음 — 로컬 JSONL trace 사용'}")
    return 0

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="quiet_agent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo"); d.add_argument("--all", action="store_true")
    d.add_argument("--now", default=os.environ.get("QUIET_AGENT_NOW", "2026-12-11T09:00:00+09:00"))
    d.set_defaults(fn=cmd_demo)
    e = sub.add_parser("eval"); e.set_defaults(fn=cmd_eval)
    t = sub.add_parser("trace"); t.set_defaults(fn=cmd_trace)
    args = ap.parse_args(argv)
    return args.fn(args)

if __name__ == "__main__":
    sys.exit(main())
