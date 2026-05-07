from __future__ import annotations

import csv
import json
from dataclasses import asdict
from pathlib import Path
from typing import Dict, List

from .airtime import nominal_lora_bitrate_bps
from .config import Config, effective_upload_interval_s, raw_application_payload_len
from .models import SimulationResult


def _safe_div(a: float, b: float) -> float:
    return a / b if b else 0.0


def compute_summary(result: SimulationResult, cfg: Config) -> Dict[str, float | int | str]:
    generated = len(result.generated_frames)
    oversize_drops = sum(1 for fr in result.frame_results.values() if fr.oversize_drop)
    eligible_frames = generated - oversize_drops
    delivered_unique = sum(1 for fr in result.frame_results.values() if fr.delivered)
    total_deliveries = len(result.deliveries)
    duplicate_uploads = max(0, total_deliveries - delivered_unique)

    mesh_tx_count = len(result.transmissions)
    mesh_tx_bytes = sum(tx.packet_bytes for tx in result.transmissions)
    mesh_airtime = sum(tx.end_s - tx.start_s for tx in result.transmissions)

    delays = [fr.first_delivery_delay_s for fr in result.frame_results.values() if fr.first_delivery_delay_s is not None]
    avg_delay = sum(delays) / len(delays) if delays else 0.0

    raw_app = sum(fr.raw_application_payload_bytes for fr in result.frame_results.values())
    app_plain = sum(fr.app_plaintext_bytes for fr in result.frame_results.values())
    frm_cipher = sum(fr.frm_payload_ciphertext_bytes for fr in result.frame_results.values())
    phy_bytes = sum(fr.phy_payload_bytes for fr in result.frame_results.values())
    compressed_frames = sum(1 for fr in result.frame_results.values() if fr.compressed)
    initial_copies = sum(fr.initial_copies for fr in result.frame_results.values() if not fr.oversize_drop)

    return {
        "algorithm": cfg.algorithm.name,
        "end_device_lzw": int(cfg.algorithm.end_device_lzw),
        "gateway_dedup": int(cfg.algorithm.gateway_dedup),
        "generated_frames": generated,
        "oversize_drops": oversize_drops,
        "eligible_frames": eligible_frames,
        "initial_mesh_copies": initial_copies,
        "initial_copy_expansion_factor": _safe_div(initial_copies, eligible_frames),
        "compressed_frames": compressed_frames,
        "compressed_frame_ratio": _safe_div(compressed_frames, generated),
        "raw_application_payload_bytes_total": raw_app,
        "app_plaintext_bytes_total_after_lzw_before_encryption": app_plain,
        "application_compression_ratio": 1.0 - _safe_div(app_plain, raw_app),
        "frm_payload_ciphertext_bytes_total": frm_cipher,
        "lorawan_phy_payload_bytes_total": phy_bytes,
        "end_device_tx_bytes": result.end_device_tx_bytes,
        "end_device_airtime_s": result.end_device_airtime_s,
        "mesh_tx_count": mesh_tx_count,
        "mesh_tx_bytes": mesh_tx_bytes,
        "avg_mesh_tx_per_eligible_frame": _safe_div(mesh_tx_count, eligible_frames),
        "offered_mesh_airtime_s": mesh_airtime,
        "total_radio_airtime_s": mesh_airtime + result.end_device_airtime_s,
        "offered_mesh_airtime_ratio_to_sim_time": _safe_div(mesh_airtime, cfg.simulation.duration_s),
        "attempted_receptions": result.attempted_receptions,
        "successful_receptions": result.successful_receptions,
        "collision_failed_receptions": result.collision_failed_receptions,
        "collision_failure_ratio": _safe_div(result.collision_failed_receptions, result.attempted_receptions),
        "pdr_unique_all_generated": _safe_div(delivered_unique, generated),
        "pdr_unique_eligible_only": _safe_div(delivered_unique, eligible_frames),
        "unique_frames_delivered": delivered_unique,
        "border_deliveries_total": total_deliveries,
        "duplicate_uploads": duplicate_uploads,
        "duplicate_upload_ratio": _safe_div(duplicate_uploads, total_deliveries),
        "avg_first_delivery_delay_s": avg_delay,
        "relay_source_dedup_drops": result.relay_source_dedup_drops,
        "border_source_dedup_drops": result.border_source_dedup_drops,
        "relay_copy_cache_drops": result.relay_copy_cache_drops,
        "border_copy_cache_drops": result.border_copy_cache_drops,
        "airtime_model": cfg.mesh.airtime_model,
        "lora_sf": cfg.mesh.lora_spreading_factor,
        "lora_bw_hz": cfg.mesh.lora_bandwidth_hz,
        "lora_cr_denominator": 4 + cfg.mesh.lora_coding_rate,
        "nominal_lora_bitrate_bps": nominal_lora_bitrate_bps(
            cfg.mesh.lora_spreading_factor,
            cfg.mesh.lora_bandwidth_hz,
            cfg.mesh.lora_coding_rate,
        ),
        "records_per_upload": cfg.payload.records_per_upload,
        "sampling_interval_s": cfg.payload.sampling_interval_s,
        "effective_upload_interval_s": effective_upload_interval_s(cfg),
        "raw_application_payload_bytes_per_uplink": raw_application_payload_len(cfg.payload.records_per_upload),
        "lorawan_fopts_bytes": cfg.payload.fopts_bytes,
        "lorawan_overhead_bytes_no_fopts_13_plus_fopts": 13 + cfg.payload.fopts_bytes,
        "max_frmpayload_bytes": cfg.payload.max_frmpayload_bytes,
        "compression_indicator": cfg.payload.compression_indicator,
    }


def write_outputs(result: SimulationResult, cfg: Config, out_dir: Path) -> Dict[str, float | int | str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = compute_summary(result, cfg)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    _write_single_row_csv(out_dir / "metrics.csv", summary)
    _write_frames_csv(out_dir / "frames.csv", result)
    _write_transmissions_csv(out_dir / "transmissions.csv", result)
    _write_deliveries_csv(out_dir / "deliveries.csv", result)
    return summary


def _write_single_row_csv(path: Path, row: Dict) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(row.keys()))
        writer.writeheader()
        writer.writerow(row)


def _write_frames_csv(path: Path, result: SimulationResult) -> None:
    rows = []
    for fr in result.frame_results.values():
        rows.append({
            "frame_id": fr.frame_id,
            "device_id": fr.device_id,
            "gen_time_s": fr.gen_time_s,
            "initial_receivers": ";".join(fr.initial_receivers),
            "initial_copies": fr.initial_copies,
            "delivered": int(fr.delivered),
            "first_delivery_time_s": fr.first_delivery_time_s if fr.first_delivery_time_s is not None else "",
            "first_delivery_delay_s": fr.first_delivery_delay_s if fr.first_delivery_delay_s is not None else "",
            "border_delivery_count": fr.border_delivery_count,
            "compressed": int(fr.compressed),
            "raw_application_payload_bytes": fr.raw_application_payload_bytes,
            "app_plaintext_bytes_after_lzw_before_encryption": fr.app_plaintext_bytes,
            "frm_payload_ciphertext_bytes": fr.frm_payload_ciphertext_bytes,
            "phy_payload_bytes": fr.phy_payload_bytes,
            "fport": fr.fport,
            "oversize_drop": int(fr.oversize_drop),
            "oversize_reason": fr.oversize_reason,
        })
    _write_rows(path, rows)


def _write_transmissions_csv(path: Path, result: SimulationResult) -> None:
    rows = []
    for tx in result.transmissions:
        up = tx.copy.uplink
        rows.append({
            "tx_id": tx.tx_id,
            "frame_id": tx.copy.frame_id,
            "source_key": tx.copy.source_key,
            "copy_id": tx.copy.copy_id,
            "origin_relay_id": tx.copy.origin_relay_id,
            "sender_id": tx.sender_id,
            "start_s": tx.start_s,
            "end_s": tx.end_s,
            "duration_s": tx.end_s - tx.start_s,
            "channel": tx.channel,
            "hop_count": tx.hop_count,
            "packet_bytes": tx.packet_bytes,
            "raw_application_payload_bytes": up.raw_application_len,
            "app_plaintext_bytes_after_lzw_before_encryption": up.app_plaintext_len,
            "frm_payload_ciphertext_bytes": up.frm_payload_len,
            "phy_payload_bytes": up.phy_payload_len,
            "lorawan_overhead_len": up.lorawan_overhead_len,
            "compressed": int(up.compressed),
            "fport": up.fport,
            "candidate_receivers": ";".join(tx.candidate_receivers),
        })
    _write_rows(path, rows)


def _write_deliveries_csv(path: Path, result: SimulationResult) -> None:
    rows = [asdict(d) for d in result.deliveries]
    _write_rows(path, rows)


def _write_rows(path: Path, rows: List[Dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def write_comparison(out_dir: Path, summaries: List[Dict]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    add_improvement_fields(summaries)
    path = out_dir / "comparison.csv"
    if summaries:
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(summaries[0].keys()))
            writer.writeheader()
            writer.writerows(summaries)
    write_markdown_summary(out_dir / "comparison_summary.md", summaries)
    return path


def add_improvement_fields(summaries: List[Dict]) -> None:
    baseline = next((s for s in summaries if s.get("algorithm") == "baseline"), summaries[0] if summaries else None)
    if not baseline:
        return
    for s in summaries:
        s["tx_count_reduction_vs_baseline"] = 1.0 - _safe_div(s["mesh_tx_count"], baseline["mesh_tx_count"])
        s["tx_bytes_reduction_vs_baseline"] = 1.0 - _safe_div(s["mesh_tx_bytes"], baseline["mesh_tx_bytes"])
        s["mesh_airtime_reduction_vs_baseline"] = 1.0 - _safe_div(s["offered_mesh_airtime_s"], baseline["offered_mesh_airtime_s"])
        s["total_airtime_reduction_vs_baseline"] = 1.0 - _safe_div(s["total_radio_airtime_s"], baseline["total_radio_airtime_s"])
        s["delay_reduction_vs_baseline"] = 1.0 - _safe_div(s["avg_first_delivery_delay_s"], baseline["avg_first_delivery_delay_s"])
        s["pdr_gain_vs_baseline"] = s["pdr_unique_eligible_only"] - baseline["pdr_unique_eligible_only"]
        s["duplicate_upload_reduction_vs_baseline"] = 1.0 - _safe_div(s["duplicate_uploads"], baseline["duplicate_uploads"])
        s["application_payload_reduction_vs_baseline"] = 1.0 - _safe_div(
            s["app_plaintext_bytes_total_after_lzw_before_encryption"],
            baseline["app_plaintext_bytes_total_after_lzw_before_encryption"],
        )


def write_markdown_summary(path: Path, summaries: List[Dict]) -> None:
    cols = [
        "algorithm",
        "records_per_upload",
        "raw_application_payload_bytes_per_uplink",
        "compressed_frame_ratio",
        "application_compression_ratio",
        "mesh_tx_count",
        "mesh_tx_bytes",
        "offered_mesh_airtime_s",
        "pdr_unique_eligible_only",
        "duplicate_uploads",
        "oversize_drops",
        "relay_source_dedup_drops",
    ]
    lines = ["# Comparison Summary", "", "| " + " | ".join(cols) + " |", "|" + "|".join(["---"] * len(cols)) + "|"]
    for s in summaries:
        vals = []
        for c in cols:
            v = s.get(c, "")
            vals.append(f"{v:.4f}" if isinstance(v, float) else str(v))
        lines.append("| " + " | ".join(vals) + " |")
    path.write_text("\n".join(lines), encoding="utf-8")
