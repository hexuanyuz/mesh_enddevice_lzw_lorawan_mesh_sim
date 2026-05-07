from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List
import copy
import yaml


@dataclass
class SimulationSection:
    seed: int = 42
    duration_s: float = 180.0
    output_dir: str = "results/default"


@dataclass
class NetworkSection:
    area_width_m: float = 2000.0
    area_height_m: float = 2000.0
    num_relays: int = 25
    num_borders: int = 1
    num_devices: int = 50
    relay_layout: str = "grid"
    border_layout: str = "center"
    relay_comm_range_m: float = 650.0
    duplicate_factor: int = 4


@dataclass
class MeshSection:
    max_hop_count: int = 4
    channels: int = 2
    mesh_overhead_bytes: int = 14
    processing_delay_s: float = 0.02
    random_backoff_s: float = 0.2

    # Fallback simple model; also documents the nominal PHY bitrate.
    data_rate_bps: float = 5468.75
    fixed_preamble_s: float = 0.0

    # LoRa airtime model. SF7/BW125kHz/CR4/5 gives nominal 5468.75 bps.
    airtime_model: str = "lora"  # lora or simple
    lora_spreading_factor: int = 7
    lora_bandwidth_hz: float = 125000.0
    lora_coding_rate: int = 1  # 1 means 4/5, 2 means 4/6, 3 means 4/7, 4 means 4/8
    lora_preamble_symbols: float = 8.0
    lora_explicit_header: bool = True
    lora_crc: bool = True
    lora_low_data_rate_optimization: str = "auto"  # auto, true, false


@dataclass
class PayloadSection:
    # forest_n: structured binary environmental samples; random_n: encrypted-like random app data;
    # pattern_n: highly repetitive data for LZW sanity testing.
    mode: str = "forest_n"

    # User-defined sampling model: sample every 10 s, accumulate n samples, then upload.
    sampling_interval_s: int = 10
    records_per_upload: int = 6
    # If <= 0, traffic interval is derived as records_per_upload * sampling_interval_s.
    upload_interval_s: int = 0

    # LoRaWAN uplink structure parameters. fopts_bytes=0 gives:
    # MHDR 1 + FHDR 7 + FPort 1 + FRMPayload + MIC 4 = FRMPayload + 13 bytes.
    fopts_bytes: int = 0
    fport_uncompressed: int = 2
    fport_compressed: int = 10

    # Compression signaling method:
    # - fport: use different FPort values; no extra bytes inside encrypted FRMPayload.
    # - header: prepend app_compression_header_bytes to the plaintext application payload before encryption.
    compression_indicator: str = "fport"  # fport or header
    app_compression_header_bytes: int = 0

    # Region/DR dependent maximum encrypted FRMPayload length. Default 222 is a common EU868 DR5
    # application-payload-size setting when FOpts is empty; adjust for your target region if needed.
    max_frmpayload_bytes: int = 222
    enforce_max_frmpayload: bool = True


@dataclass
class TrafficSection:
    # If <= 0, derived from payload.upload_interval_s, or records_per_upload * sampling_interval_s.
    uplink_interval_s: float = 0.0
    jitter_s: float = 3.0
    random_initial_offset: bool = True


@dataclass
class AlgorithmSection:
    name: str = "ed_lzw_gw_dedup"
    end_device_lzw: bool = True
    gateway_dedup: bool = True
    lzw_min_payload_bytes: int = 32
    lzw_min_gain_ratio: float = 0.00
    dedup_at_relay: bool = True
    dedup_at_border: bool = True


@dataclass
class PlotsSection:
    enabled: bool = True
    dpi: int = 160


@dataclass
class Config:
    simulation: SimulationSection
    network: NetworkSection
    mesh: MeshSection
    payload: PayloadSection
    traffic: TrafficSection
    algorithm: AlgorithmSection
    plots: PlotsSection


def load_yaml(path: str | Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def deep_update(base: Dict[str, Any], dotted_key: str, value: Any) -> None:
    cur = base
    parts = dotted_key.split(".")
    for p in parts[:-1]:
        if p not in cur or not isinstance(cur[p], dict):
            cur[p] = {}
        cur = cur[p]
    cur[parts[-1]] = parse_value(value)


def parse_value(value: str) -> Any:
    if not isinstance(value, str):
        return value
    low = value.lower()
    if low in {"true", "false"}:
        return low == "true"
    if low in {"none", "null"}:
        return None
    try:
        if "." in value or "e" in low:
            return float(value)
        return int(value)
    except ValueError:
        return value


def apply_overrides(data: Dict[str, Any], overrides: List[str]) -> Dict[str, Any]:
    out = copy.deepcopy(data)
    for item in overrides:
        if "=" not in item:
            raise ValueError(f"Override must be key=value, got: {item}")
        k, v = item.split("=", 1)
        deep_update(out, k, v)
    return out


def build_config(data: Dict[str, Any]) -> Config:
    def section(cls, name):
        return cls(**(data.get(name, {}) or {}))

    return Config(
        simulation=section(SimulationSection, "simulation"),
        network=section(NetworkSection, "network"),
        mesh=section(MeshSection, "mesh"),
        payload=section(PayloadSection, "payload"),
        traffic=section(TrafficSection, "traffic"),
        algorithm=section(AlgorithmSection, "algorithm"),
        plots=section(PlotsSection, "plots"),
    )


def set_algorithm(data: Dict[str, Any], name: str) -> Dict[str, Any]:
    out = copy.deepcopy(data)
    alg = out.setdefault("algorithm", {})
    alg["name"] = name

    if name == "baseline":
        alg["end_device_lzw"] = False
        alg["gateway_dedup"] = False
    elif name == "ed_lzw":
        alg["end_device_lzw"] = True
        alg["gateway_dedup"] = False
    elif name == "gw_dedup":
        alg["end_device_lzw"] = False
        alg["gateway_dedup"] = True
    elif name in {"ed_lzw_gw_dedup", "ldf_lzw"}:
        alg["end_device_lzw"] = True
        alg["gateway_dedup"] = True
        alg["name"] = "ed_lzw_gw_dedup"
    else:
        raise ValueError(f"Unknown algorithm: {name}")
    return out


def effective_upload_interval_s(cfg: Config) -> float:
    if cfg.traffic.uplink_interval_s and cfg.traffic.uplink_interval_s > 0:
        return float(cfg.traffic.uplink_interval_s)
    if cfg.payload.upload_interval_s and cfg.payload.upload_interval_s > 0:
        return float(cfg.payload.upload_interval_s)
    return float(cfg.payload.records_per_upload * cfg.payload.sampling_interval_s)


def raw_application_payload_len(records_per_upload: int) -> int:
    if records_per_upload <= 0:
        return 0
    return 4 + 15 + (records_per_upload - 1) * 12
