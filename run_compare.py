from __future__ import annotations

import argparse
import copy
from pathlib import Path

from src.config import apply_overrides, build_config, load_yaml, set_algorithm
from src.experiment import make_common_topology_and_frames, run_once
from src.metrics import compute_summary, write_comparison, write_outputs
from src.plotting import plot_comparison

ALGORITHMS = ["baseline", "ed_lzw", "gw_dedup", "ed_lzw_gw_dedup"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare End-Device LZW and Gateway dedup strategies.")
    parser.add_argument("--config", default="config/default.yaml")
    parser.add_argument("--output", default="results/compare_default")
    parser.add_argument("--algorithms", default=",".join(ALGORITHMS))
    parser.add_argument("--set", action="append", default=[], help="Override config value, e.g. --set network.num_devices=100")
    parser.add_argument("--save-details", action="store_true")
    args = parser.parse_args()

    base = load_yaml(args.config)
    base = apply_overrides(base, args.set)
    base.setdefault("simulation", {})["output_dir"] = args.output

    common_cfg = build_config(base)
    topology, frames = make_common_topology_and_frames(common_cfg)

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    summaries = []
    algorithms = [a.strip() for a in args.algorithms.split(",") if a.strip()]
    for alg in algorithms:
        alg_data = set_algorithm(base, alg)
        alg_data.setdefault("simulation", {})["output_dir"] = str(out / alg)
        cfg = build_config(alg_data)
        result = run_once(cfg, topology, frames)
        run_dir = out / cfg.algorithm.name
        if args.save_details:
            summary = write_outputs(result, cfg, run_dir)
        else:
            summary = compute_summary(result, cfg)
        summaries.append(summary)
        print(
            f"{cfg.algorithm.name:18s} "
            f"tx={summary['mesh_tx_count']:6d} "
            f"bytes={summary['mesh_tx_bytes']:9d} "
            f"mesh_air={summary['offered_mesh_airtime_s']:8.2f}s "
            f"PDR={summary['pdr_unique_eligible_only']:.3f} "
            f"dup_upload={summary['duplicate_uploads']} "
            f"app_comp={summary['application_compression_ratio']:.3f}"
        )

    csv_path = write_comparison(out, summaries)
    if common_cfg.plots.enabled:
        plot_comparison(csv_path, out, dpi=common_cfg.plots.dpi)
    print(f"\nWrote comparison to: {csv_path}")


if __name__ == "__main__":
    main()
