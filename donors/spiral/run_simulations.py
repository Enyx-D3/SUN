"""Run reproducible, labelled synthetic stress scenarios with RuntimeX graph planning.

No GPT/Claude/other model calls. All token values are *assumed accounting units*.
"""

import argparse
import json
import statistics
from dataclasses import replace
from pathlib import Path

from b2_spiral import Config, SpiralSimulator


def percentile(values: list[float], portion: float) -> float:
    ordered=sorted(values)
    if not ordered:
        return 0
    return ordered[min(len(ordered)-1,int((len(ordered)-1)*portion))]


def scenarios() -> dict[str,Config]:
    base=Config()
    return {
        "normal": base,
        "low_capacity": replace(base,max_expert_lanes=1,
                                automatic_capacity_per_tick=8),
        "heavy_branching": replace(base,branch_probability=.65,
                                   max_depth=5,max_created_tasks=1800),
        "high_error": replace(base,exception_probability=.48,
                              expert_only_probability=.25,medium_error_probability=.16),
        "no_automatic_rule": replace(base,expert_only_probability=1.0,
                                     exception_probability=.35),
        "disabled_graph_ablation": replace(base,use_recovered_graph_planner=False),
    }


def run_matrix(runs: int, seed_start: int=1) -> dict:
    if runs<1:
        raise ValueError("runs must be positive")
    results={}
    for name,config in scenarios().items():
        trials=[]
        for seed in range(seed_start,seed_start+runs):
            sim=SpiralSimulator(config,seed)
            report=sim.run(1200)
            # A second independent check (the simulator checks per run too).
            sim.assert_invariants()
            trials.append(report)
        results[name]={
            "runs":len(trials),
            "fully_verified_synthetic_runs":sum(t["status"]=="VERIFIED_SYNTHETIC_SCOPE" for t in trials),
            "quarantine_runs":sum(t["quarantined"]>0 for t in trials),
            "budget_yield_runs":sum(t["status"]=="BOUNDED_YIELD" for t in trials),
            "total_accepted_tasks":sum(t["verified"] for t in trials),
            "total_child_tasks":sum(t["child_tasks_opened"] for t in trials),
            "total_auto_errors_detected":sum(t["automatic_errors_caught"] for t in trials),
            "total_medium_errors_detected":sum(t["medium_errors_caught"] for t in trials),
            "peak_elastic_expert_lanes":max(t["peak_medium_expert_lanes"] for t in trials),
            "smart_calls_per_run_median":statistics.median(t["smart_calls"] for t in trials),
            "smart_tokens_assumed_median":statistics.median(t["smart_tokens_assumed"] for t in trials),
            "medium_tokens_assumed_median":statistics.median(t["medium_tokens_assumed"] for t in trials),
            "virtual_ticks_p95":percentile([t["virtual_ticks"] for t in trials],.95),
            "hypothetical_smart_token_reduction_median_pct":round(100*statistics.median(
                t["hypothetical_smart_token_reduction"] for t in trials),3),
            "graph_advisories_total":sum(t["recovered_graph_planner_advisories"] for t in trials),
            "graph_failure_runs":sum(t["recovered_graph_failure"] is not None for t in trials),
            "example_seed":trials[0],
        }
    return {"measurement_type":"DETERMINISTIC_SYNTHETIC_SIMULATION",
            "disclaimer":"Synthetic affine jobs, deterministic hash-seeded mistakes, independent exact oracle; no actual AI calls, tokens, or production accuracy measured.",
            "runtime_source":"BRAIN2_RUNTIMEX_CP003_SDK_ARCHAEOLOGY_GRAPH_ATTACHED / MGB_CP018 SDK ReasonGraph v2.3",
            "seed_start":seed_start,"runs_per_scenario":runs,
            "total_runs":runs*len(results),"scenarios":results}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--runs",type=int,default=200)
    parser.add_argument("--seed-start",type=int,default=1)
    parser.add_argument("--output",type=Path,default=Path("SIMULATION_RESULTS.json"))
    args=parser.parse_args()
    result=run_matrix(args.runs,args.seed_start)
    args.output.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({"runs":result["total_runs"],"output":str(args.output),
                     "summary":{k:{x:v for x,v in data.items() if x!="example_seed"}
                                for k,data in result["scenarios"].items()}},indent=2))


if __name__=="__main__":
    main()
