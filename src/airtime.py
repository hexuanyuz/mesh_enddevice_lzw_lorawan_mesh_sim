from __future__ import annotations

import math
from .config import MeshSection


def nominal_lora_bitrate_bps(spreading_factor: int, bandwidth_hz: float, coding_rate: int) -> float:
    """Nominal LoRa bitrate approximation.

    coding_rate=1 means 4/5, 2 means 4/6, 3 means 4/7, 4 means 4/8.
    SF7, BW125kHz, CR4/5 -> 7 * 125000 / 2^7 * 4/5 = 5468.75 bps.
    """
    cr = 4.0 / (4.0 + coding_rate)
    return spreading_factor * bandwidth_hz / (2 ** spreading_factor) * cr


def lora_airtime_s(
    payload_bytes: int,
    spreading_factor: int = 7,
    bandwidth_hz: float = 125000.0,
    coding_rate: int = 1,
    preamble_symbols: float = 8.0,
    explicit_header: bool = True,
    crc: bool = True,
    low_data_rate_optimization: str = "auto",
) -> float:
    sf = int(spreading_factor)
    bw = float(bandwidth_hz)
    cr = int(coding_rate)
    pl = max(0, int(payload_bytes))

    tsym = (2 ** sf) / bw
    if low_data_rate_optimization == "auto":
        de = 1 if tsym >= 0.016 else 0
    elif str(low_data_rate_optimization).lower() == "true":
        de = 1
    else:
        de = 0

    ih = 0 if explicit_header else 1
    crc_bit = 1 if crc else 0

    numerator = 8 * pl - 4 * sf + 28 + 16 * crc_bit - 20 * ih
    denominator = 4 * (sf - 2 * de)
    payload_symb_nb = 8 + max(math.ceil(numerator / denominator) * (cr + 4), 0)

    t_preamble = (preamble_symbols + 4.25) * tsym
    t_payload = payload_symb_nb * tsym
    return t_preamble + t_payload


def packet_bytes(mesh_overhead_bytes: int, phy_payload_bytes: int) -> int:
    return int(mesh_overhead_bytes) + int(phy_payload_bytes)


def airtime_s(payload_bytes: int, mesh: MeshSection) -> float:
    if mesh.airtime_model == "simple":
        return mesh.fixed_preamble_s + payload_bytes * 8.0 / mesh.data_rate_bps
    if mesh.airtime_model == "lora":
        return lora_airtime_s(
            payload_bytes=payload_bytes,
            spreading_factor=mesh.lora_spreading_factor,
            bandwidth_hz=mesh.lora_bandwidth_hz,
            coding_rate=mesh.lora_coding_rate,
            preamble_symbols=mesh.lora_preamble_symbols,
            explicit_header=mesh.lora_explicit_header,
            crc=mesh.lora_crc,
            low_data_rate_optimization=mesh.lora_low_data_rate_optimization,
        )
    raise ValueError(f"Unknown airtime model: {mesh.airtime_model}")
