from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional


@dataclass(frozen=True)
class Position:
    x: float
    y: float


@dataclass
class Topology:
    relays: Dict[str, Position]
    borders: Dict[str, Position]
    devices: Dict[str, Position]
    relay_neighbors: Dict[str, List[str]]


@dataclass(frozen=True)
class UplinkPayload:
    """Payload after the End Device has built a LoRaWAN uplink.

    raw_application_payload_bytes:
        Plain application data before LoRaWAN encryption, e.g. 79 bytes for n=6.
    app_plaintext_bytes:
        Plaintext placed into FRMPayload before LoRaWAN encryption. If LZW is enabled
        and useful, this is compressed bytes, optionally with a small app header.
    frm_payload_ciphertext_bytes:
        Simulated encrypted FRMPayload field. Gateways see this, not app_plaintext_bytes.
    phy_payload_bytes:
        Complete simulated LoRaWAN PHYPayload = MHDR | FHDR | FPort | encrypted FRMPayload | MIC.
    """

    raw_application_payload_bytes: bytes
    app_plaintext_bytes: bytes
    frm_payload_ciphertext_bytes: bytes
    phy_payload_bytes: bytes
    raw_application_len: int
    app_plaintext_len: int
    frm_payload_len: int
    phy_payload_len: int
    compressed: bool
    algorithm: str
    compression_indicator: str
    fport: int
    lorawan_overhead_len: int
    oversize: bool = False
    oversize_reason: str = ""

    @property
    def compression_ratio(self) -> float:
        if self.raw_application_len <= 0:
            return 0.0
        return 1.0 - (self.app_plaintext_len / self.raw_application_len)


@dataclass(frozen=True)
class Frame:
    frame_id: str
    device_id: str
    seq: int
    gen_time_s: float
    raw_application_payload: bytes


@dataclass(frozen=True)
class MeshCopy:
    frame_id: str
    source_key: str
    origin_relay_id: str
    copy_id: str
    uplink: UplinkPayload


@dataclass
class Transmission:
    tx_id: int
    copy: MeshCopy
    sender_id: str
    start_s: float
    end_s: float
    channel: int
    hop_count: int
    packet_bytes: int
    candidate_receivers: Tuple[str, ...]


@dataclass
class Delivery:
    frame_id: str
    source_key: str
    copy_id: str
    border_id: str
    origin_relay_id: str
    receive_time_s: float
    hop_count: int
    delay_s: float
    compressed: bool
    packet_bytes: int
    phy_payload_bytes: int
    frm_payload_bytes: int


@dataclass
class FrameResult:
    frame_id: str
    device_id: str
    gen_time_s: float
    initial_receivers: List[str] = field(default_factory=list)
    initial_copies: int = 0
    delivered: bool = False
    first_delivery_time_s: Optional[float] = None
    border_delivery_count: int = 0
    compressed: bool = False
    raw_application_payload_bytes: int = 0
    app_plaintext_bytes: int = 0
    frm_payload_ciphertext_bytes: int = 0
    phy_payload_bytes: int = 0
    fport: int = 0
    oversize_drop: bool = False
    oversize_reason: str = ""

    @property
    def first_delivery_delay_s(self) -> Optional[float]:
        if self.first_delivery_time_s is None:
            return None
        return self.first_delivery_time_s - self.gen_time_s


@dataclass
class SimulationResult:
    generated_frames: List[Frame]
    frame_results: Dict[str, FrameResult]
    transmissions: List[Transmission]
    deliveries: List[Delivery]
    attempted_receptions: int
    successful_receptions: int
    collision_failed_receptions: int
    relay_source_dedup_drops: int
    border_source_dedup_drops: int
    relay_copy_cache_drops: int
    border_copy_cache_drops: int
    end_device_airtime_s: float
    end_device_tx_bytes: int
