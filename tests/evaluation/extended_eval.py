"""Extended scenario evaluation against real processes (complements `evaluate`).

Labels in scenarios.json were written by hand from the round1 documents; the
supplied questions.json retrieval set is scored the same way for comparison.

Run from the repository root:
    PYTHONPATH=src:. python tests/evaluation/extended_eval.py \
        --output reports/evaluation-results.json --summary reports/evaluation-summary.md
"""

import argparse
import json
import math
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
K = 5


def free_port() -> int:
    with socket.socket() as connection:
        connection.bind(("127.0.0.1", 0))
        return connection.getsockname()[1]


def wait_ready(url: str, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=0.5, trust_env=False).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.05)
    raise RuntimeError("not ready")


def body_for(scenario: dict) -> dict:
    body = dict(scenario["body"])
    pad = body.pop("pad_to", None)
    if pad:
        body["query"] = (body["query"] + " " + "x" * pad)[:pad]
    return body


def rank_metrics(returned: list[str], relevant: list[str]) -> dict:
    """Document-level metrics over the first K results (first chunk of a document counts)."""
    seen: list[str] = []
    for doc_id in returned[:K]:
        if doc_id not in seen:
            seen.append(doc_id)
    ranks = [index + 1 for index, doc_id in enumerate(seen) if doc_id in relevant]
    first = ranks[0] if ranks else None
    dcg = sum(1 / math.log2(rank + 1) for rank in ranks)
    ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(len(relevant), K) + 1))
    return {
        "hit_at_5": first is not None,
        "first_relevant_rank": first,
        "reciprocal_rank": 1 / first if first else 0.0,
        "recall_at_5": len(ranks) / len(relevant),
        "ndcg_at_5": round(dcg / ideal, 4) if ideal else 0.0,
    }


def check(scenario: dict, status: int, body: dict) -> tuple[bool, list[str], dict]:
    expect = scenario["expect"]
    problems: list[str] = []
    metrics: dict = {}
    if status != expect["status"]:
        problems.append(f"status {status} != {expect['status']}")
        return False, problems, metrics
    results = body.get("results", []) if isinstance(body, dict) else []
    returned = [item["doc_id"] for item in results]
    exposed = set(returned) | {c["doc_id"] for c in body.get("citations", []) or []}
    if "relevant" in expect:
        metrics = rank_metrics(returned, expect["relevant"])
        if not metrics["hit_at_5"]:
            problems.append("no relevant document in top 5")
    if "max_results" in expect and len(results) > expect["max_results"]:
        problems.append("too many results")
    if "only_doc_types" in expect:
        # doc_type is not in the response; the manifest is the reference.
        manifest = {
            row["doc_id"]: row["doc_type"]
            for row in map(json.loads, (ROOT / "data/round1/manifest.jsonl").read_text().splitlines())
        }
        if any(manifest[doc] not in expect["only_doc_types"] for doc in returned):
            problems.append("doc_type filter widened results")
    if returned and returned[0] in expect.get("not_first", []):
        problems.append("distractor ranked first")
    if set(expect.get("forbidden", [])) & exposed:
        problems.append("forbidden document exposed")
    answer = body.get("answer") or ""
    for phrase in expect.get("answer_contains", []):
        if phrase not in answer:
            problems.append(f"answer lacks '{phrase}'")
    for phrase in expect.get("answer_not_contains", []):
        if phrase in json.dumps(body):
            problems.append(f"response contains '{phrase}'")
    cited = {c["doc_id"] for c in body.get("citations", []) or []}
    if not set(expect.get("cited", [])) <= cited:
        problems.append("expected citation missing")
    if "reason" in expect and body.get("reason") != expect["reason"]:
        problems.append(f"reason {body.get('reason')} != {expect['reason']}")
    return not problems, problems, metrics


def summarise_retrieval(rows: list[dict]) -> dict:
    scored = [row for row in rows if row.get("metrics")]
    if not scored:
        return {}
    n = len(scored)
    return {
        "questions": n,
        "hit_at_5": round(sum(r["metrics"]["hit_at_5"] for r in scored) / n, 4),
        "mrr_at_5": round(sum(r["metrics"]["reciprocal_rank"] for r in scored) / n, 4),
        "recall_at_5": round(sum(r["metrics"]["recall_at_5"] for r in scored) / n, 4),
        "ndcg_at_5": round(sum(r["metrics"]["ndcg_at_5"] for r in scored) / n, 4),
        "precision_at_1": round(
            sum(r["metrics"]["first_relevant_rank"] == 1 for r in scored) / n, 4
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args()
    scenarios = json.loads((Path(__file__).parent / "scenarios.json").read_text(encoding="utf-8"))
    supplied = [
        {
            "id": q["id"],
            "category": "supplied-retrieval",
            "endpoint": "/search",
            "token": q["token"],
            "body": {"query": q["query"], "top_k": 5},
            "expect": {"status": 200, "relevant": q["expected_doc_ids"]},
        }
        for q in json.loads((ROOT / "questions.json").read_text())
        if q["kind"] == "retrieval"
    ]
    port, sim_port = free_port(), free_port()
    processes: list[subprocess.Popen[bytes]] = []
    rows: list[dict] = []
    with tempfile.TemporaryDirectory() as store:
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join((str(ROOT / "src"), str(ROOT))),
            "PORT": str(port),
            "SIM_PORT": str(sim_port),
            "DATA_DIR": store,
        }
        try:
            sim = [sys.executable, "-c", "from sim.__main__ import main; raise SystemExit(main())"]
            processes.append(subprocess.Popen(sim, cwd=ROOT, env=env, stderr=subprocess.DEVNULL))
            wait_ready(f"http://127.0.0.1:{sim_port}/")
            code = "from harbourline_search.cli import ingest; raise SystemExit(ingest())"
            subprocess.run(
                [sys.executable, "-c", code, "round1"], cwd=ROOT, env=env, capture_output=True, check=True
            )
            code = "from harbourline_search.cli import serve; raise SystemExit(serve())"
            processes.append(
                subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, env=env, stderr=subprocess.DEVNULL)
            )
            wait_ready(f"http://127.0.0.1:{port}/health")
            with httpx.Client(trust_env=False, timeout=10) as client:
                for scenario in supplied + scenarios:
                    body = body_for(scenario)
                    started = time.perf_counter()
                    response = client.post(
                        f"http://127.0.0.1:{port}{scenario['endpoint']}",
                        json=body,
                        headers={"Authorization": f"Bearer {scenario['token']}"},
                    )
                    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
                    payload = response.json()
                    passed, problems, metrics = check(scenario, response.status_code, payload)
                    results = payload.get("results", []) if isinstance(payload, dict) else []
                    rows.append(
                        {
                            "id": scenario["id"],
                            "category": scenario["category"],
                            "endpoint": scenario["endpoint"],
                            "token": scenario["token"],
                            "query": body.get("query") if len(str(body.get("query"))) <= 120 else f"<{len(body['query'])} chars>",
                            "request_extra": {k: v for k, v in body.items() if k != "query"},
                            "expected": scenario["expect"],
                            "actual": {
                                "status": response.status_code,
                                "top5_doc_ids": [r["doc_id"] for r in results[:5]],
                                "answer": payload.get("answer") if isinstance(payload, dict) else None,
                                "reason": payload.get("reason") if isinstance(payload, dict) else None,
                                "cited": [c["doc_id"] for c in payload.get("citations", []) or []]
                                if isinstance(payload, dict)
                                else [],
                                "error": (payload.get("error") or {}).get("code") if isinstance(payload, dict) else None,
                            },
                            "metrics": metrics,
                            "passed": passed,
                            "problems": problems,
                            "latency_ms": elapsed_ms,
                            "note": scenario.get("note", ""),
                        }
                    )
        finally:
            for process in reversed(processes):
                process.terminate()
                process.wait(timeout=5)
    supplied_rows = [r for r in rows if r["category"] == "supplied-retrieval"]
    authored_rows = [r for r in rows if r["category"] != "supplied-retrieval"]
    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "method": "Real ingest + service + simulator processes; one request per scenario.",
        "retrieval_metrics": {
            "supplied_questions": summarise_retrieval(supplied_rows),
            "authored_scenarios": summarise_retrieval(authored_rows),
        },
        "by_category": {
            category: {
                "passed": sum(r["passed"] for r in rows if r["category"] == category),
                "total": sum(1 for r in rows if r["category"] == category),
            }
            for category in dict.fromkeys(r["category"] for r in rows)
        },
        "scenarios": rows,
    }
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = [
        "# Extended evaluation summary",
        "",
        f"Generated {report['generated_at']} by `tests/evaluation/extended_eval.py` (actual runs).",
        "",
        "## Pass counts by category",
        "",
        "| Category | Passed | Total |",
        "| --- | --- | --- |",
    ]
    for category, counts in report["by_category"].items():
        lines.append(f"| {category} | {counts['passed']} | {counts['total']} |")
    lines += ["", "## Retrieval metrics (document level, K=5)", ""]
    lines += ["| Set | Questions | Hit@5 | MRR@5 | Recall@5 | nDCG@5 | P@1 |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for name, values in report["retrieval_metrics"].items():
        if values:
            lines.append(
                f"| {name} | {values['questions']} | {values['hit_at_5']} | {values['mrr_at_5']} | "
                f"{values['recall_at_5']} | {values['ndcg_at_5']} | {values['precision_at_1']} |"
            )
    lines += ["", "## Scenarios", "", "| Test ID | Input | Expected Result | Actual Result | Status |", "| --- | --- | --- | --- | --- |"]
    for row in rows:
        expected = json.dumps(row["expected"], ensure_ascii=False).replace("|", "\\|")
        actual = row["actual"]
        actual_text = f"{actual['status']}"
        if actual["error"]:
            actual_text += f" {actual['error']}"
        if actual["top5_doc_ids"]:
            actual_text += f"; top5 {actual['top5_doc_ids']}"
        if row["endpoint"] == "/answer":
            actual_text += f"; reason {actual['reason']}; cited {actual['cited']}"
        input_text = f"{row['endpoint']} [{row['token'].split('-')[0]}] {row['query']}"
        if row["request_extra"]:
            input_text += f" {json.dumps(row['request_extra'])}"
        status = "PASS" if row["passed"] else "FAIL: " + "; ".join(row["problems"])
        lines.append(f"| {row['id']} | {input_text.replace('|', '/')} | {expected} | {actual_text} | {status} |")
    args.summary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"by_category": report["by_category"], "retrieval_metrics": report["retrieval_metrics"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
