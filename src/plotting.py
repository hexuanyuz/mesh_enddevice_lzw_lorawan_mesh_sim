from __future__ import annotations

from pathlib import Path
import csv


def _try_import():
    try:
        import matplotlib.pyplot as plt
        return plt
    except Exception:
        return None


def plot_comparison(csv_path: Path, out_dir: Path, dpi: int = 160) -> None:
    plt = _try_import()
    if plt is None or not csv_path.exists():
        return
    with open(csv_path, "r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return
    metrics = [
        ("mesh_tx_count", "Mesh transmissions"),
        ("mesh_tx_bytes", "Mesh bytes"),
        ("offered_mesh_airtime_s", "Mesh airtime (s)"),
        ("total_radio_airtime_s", "Total radio airtime (s)"),
        ("pdr_unique_eligible_only", "Unique PDR"),
        ("duplicate_uploads", "Duplicate uploads"),
        ("avg_first_delivery_delay_s", "Avg first-delivery delay (s)"),
        ("application_compression_ratio", "Application-payload compression ratio"),
        ("oversize_drops", "Oversize drops"),
    ]
    algs = [r["algorithm"] for r in rows]
    for key, title in metrics:
        vals = [float(r.get(key, 0) or 0) for r in rows]
        fig = plt.figure(figsize=(8, 4))
        ax = fig.add_subplot(111)
        ax.bar(algs, vals)
        ax.set_title(title)
        ax.set_ylabel(key)
        ax.tick_params(axis="x", rotation=20)
        fig.tight_layout()
        fig.savefig(out_dir / f"compare_{key}.png", dpi=dpi)
        plt.close(fig)
