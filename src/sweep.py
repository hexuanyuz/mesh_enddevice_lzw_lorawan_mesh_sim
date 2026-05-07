from __future__ import annotations

import argparse
import csv
import copy
from pathlib import Path

from .config import apply_overrides, build_config, load_yaml, set_algorithm
from .experiment import make_common_topology_and_frames, run_once
from .metrics import compute_summary

ALGORITHMS = ["baseline", "ed_lzw", "gw_dedup", "ed_lzw_gw_dedup"]


def _parse_list(s: str, cast):
    return [cast(x.strip()) for x in s.split(",") if x.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(description="Parameter sweep for End-Device LZW-before-encryption + Gateway dedup simulation.")
    parser.add_argument("--config", default="config/default.yaml")
    parser.add_argument("--output", default="results/sweep")
    parser.add_argument("--duplicate-factors", default="1,2,3,4,5")
    parser.add_argument("--num-devices", default="20,50,100")
    parser.add_argument("--records-per-upload", default="3,6,9,12,15,18")
    parser.add_argument("--payload-modes", default="forest_n")
    parser.add_argument("--seeds", default="1,2,3")
    parser.add_argument("--set", action="append", default=[])
    args = parser.parse_args()

    dup_values = _parse_list(args.duplicate_factors, int)
    dev_values = _parse_list(args.num_devices, int)
    record_values = _parse_list(args.records_per_upload, int)
    payload_modes = _parse_list(args.payload_modes, str)
    seeds = _parse_list(args.seeds, int)

    rows = []
    base0 = apply_overrides(load_yaml(args.config), args.set)
    for dup in dup_values:
        for ndev in dev_values:
            for records in record_values:
                for mode in payload_modes:
                    for seed in seeds:
                        common = copy.deepcopy(base0)
                        common.setdefault("network", {})["duplicate_factor"] = dup
                        common.setdefault("network", {})["num_devices"] = ndev
                        common.setdefault("payload", {})["records_per_upload"] = records
                        common.setdefault("payload", {})["mode"] = mode
                        common.setdefault("simulation", {})["seed"] = seed
                        common_cfg = build_config(common)
                        topology, frames = make_common_topology_and_frames(common_cfg)
                        for alg in ALGORITHMS:
                            data = set_algorithm(common, alg)
                            cfg = build_config(data)
                            result = run_once(cfg, topology, frames)
                            summary = compute_summary(result, cfg)
                            summary["sweep_duplicate_factor"] = dup
                            summary["sweep_num_devices"] = ndev
                            summary["sweep_records_per_upload"] = records
                            summary["sweep_payload_mode"] = mode
                            summary["sweep_seed"] = seed
                            rows.append(summary)
                            print(
                                f"dup={dup} devices={ndev} n={records} mode={mode} "
                                f"seed={seed} alg={summary['algorithm']} tx={summary['mesh_tx_count']} "
                                f"app_comp={summary['application_compression_ratio']:.3f} oversize={summary['oversize_drops']}"
                            )

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "sweep_results.csv"
    if rows:
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()
