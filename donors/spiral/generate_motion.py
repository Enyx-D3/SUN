"""Build a standalone motion visualization from a real B2 Spiral simulation.

The accepted job order and branch topology come from the simulator. The
animation's durations and screen geometry are illustrative, not wall time.
"""

import argparse
import json
from pathlib import Path

from b2_spiral import Config, SpiralSimulator


def export(seed: int = 7, output: Path = Path("B2_SPIRAL_MOTION.html")) -> dict:
    sim = SpiralSimulator(Config(), seed=seed)
    vertical_ids = set(sim.accepted)
    report = sim.run()
    # Python dict insertion order preserves each successful verification order.
    sequence = [task_id for task_id in sim.accepted]
    work = []
    for number, task_id in enumerate(sequence):
        task = sim.tasks[task_id]
        work.append({"id": task_id, "stage": task.step, "depth": task.depth,
                     "parent": task.parent, "route": sim.accepted[task_id]["route"],
                     "is_vertical": task_id in vertical_ids,
                     "is_exception": task.offset != 10,
                     "sequence": number})
    payload = {"source": "Simulator verified acceptance order; illustrative screen-time interpolation",
               "seed": seed, "initial_steps": sim.config.initial_steps,
               "main_steps": sim.main_steps, "vertical_by_step": report["vertical_seeded_by_step"],
               "initial_work_by_step": report["initial_work_by_step"],
               "summary": report, "tasks": work}
    template = Path(__file__).with_name("motion_view.template.html").read_text(encoding="utf-8")
    html = template.replace("__MOTION_DATA_JSON__", json.dumps(payload, separators=(",", ":")))
    output.write_text(html, encoding="utf-8")
    return {"output": str(output), "source_tasks": len(work),
            "vertical_verified": len(vertical_ids), "status": report["status"]}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--output", type=Path, default=Path("B2_SPIRAL_MOTION.html"))
    a = p.parse_args()
    print(json.dumps(export(a.seed, a.output), indent=2))
