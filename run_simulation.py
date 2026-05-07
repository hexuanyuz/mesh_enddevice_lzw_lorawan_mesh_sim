from __future__ import annotations

import argparse
from pathlib import Path

from src.config import apply_overrides, build_config, load_yaml, set_algorithm
from src.experiment import make_common_topology_and_frames, run_once
from src.metrics import write_outputs


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one Mesh simulation strategy.")
    parser.add_argument("--config", default="config/default.yaml")
    parser.add_argument("--algorithm", default="ed_lzw_gw_dedup", choices=["baseline", "ed_lzw", "gw_dedup", "ed_lzw_gw_dedup", "ldf_lzw"])
    parser.add_argument("--output", default="results/single")
    parser.add_argument("--set", action="append", default=[])
    args = parser.parse_args()

    data = load_yaml(args.config)
    data = set_algorithm(data, args.algorithm)
    data = apply_overrides(data, args.set)
    data.setdefault("simulation", {})["output_dir"] = args.output
    cfg = build_config(data)

    topology, frames = make_common_topology_and_frames(cfg)
    result = run_once(cfg, topology, frames)
    summary = write_outputs(result, cfg, Path(args.output))
    print(summary)


if __name__ == "__main__":
    main()
