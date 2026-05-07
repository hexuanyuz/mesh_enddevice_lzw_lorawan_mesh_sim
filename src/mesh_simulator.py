from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import heapq
import random
from typing import Dict, List, Tuple

from .airtime import airtime_s, packet_bytes
from .config import Config
from .models import (
    Delivery,
    Frame,
    FrameResult,
    MeshCopy,
    SimulationResult,
    Topology,
    Transmission,
)
from .payload_codec import prepare_end_device_uplink, source_key_from_phy_payload
from .topology import mesh_candidate_receivers, nearest_relays_for_device, receiver_can_hear


@dataclass(order=True)
class QueueItem:
    start_s: float
    tx_id: int


def _interval_overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> bool:
    return a_start < b_end and b_start < a_end


class MeshSimulator:
    """Discrete-event simulator for ChirpStack-like Gateway Mesh flooding.

    Design modeled here:
      - LZW runs on End Device before LoRaWAN FRMPayload encryption.
      - Gateway does not run LZW and cannot see plaintext application bytes.
      - Gateway hashes complete LoRaWAN PHYPayload for source deduplication.
      - Relay-to-Relay and Relay-to-Border transmission time uses LoRa airtime.
    """

    def __init__(self, cfg: Config, topology: Topology, rng: random.Random) -> None:
        self.cfg = cfg
        self.topology = topology
        self.rng = rng

        self.heap: List[QueueItem] = []
        self.tx_by_id: Dict[int, Transmission] = {}
        self.transmissions: List[Transmission] = []
        self.deliveries: List[Delivery] = []
        self.next_tx_id = 0

        self.receiver_channel_index: Dict[Tuple[str, int], List[int]] = defaultdict(list)

        self.frame_results: Dict[str, FrameResult] = {}

        self.relay_seen_copy: Dict[str, set[str]] = defaultdict(set)
        self.border_seen_copy: Dict[str, set[str]] = defaultdict(set)
        self.relay_seen_source: Dict[str, set[str]] = defaultdict(set)
        self.border_seen_source: Dict[str, set[str]] = defaultdict(set)

        self.attempted_receptions = 0
        self.successful_receptions = 0
        self.collision_failed_receptions = 0
        self.relay_source_dedup_drops = 0
        self.border_source_dedup_drops = 0
        self.relay_copy_cache_drops = 0
        self.border_copy_cache_drops = 0
        self.end_device_airtime_total_s = 0.0
        self.end_device_tx_bytes_total = 0

    def run(self, frames: List[Frame]) -> SimulationResult:
        for frame in frames:
            self.frame_results[frame.frame_id] = FrameResult(
                frame_id=frame.frame_id,
                device_id=frame.device_id,
                gen_time_s=frame.gen_time_s,
                raw_application_payload_bytes=len(frame.raw_application_payload),
            )
            self._schedule_initial_mesh_copies(frame)

        while self.heap:
            item = heapq.heappop(self.heap)
            tx = self.tx_by_id[item.tx_id]
            self._process_transmission(tx)

        return SimulationResult(
            generated_frames=frames,
            frame_results=self.frame_results,
            transmissions=self.transmissions,
            deliveries=self.deliveries,
            attempted_receptions=self.attempted_receptions,
            successful_receptions=self.successful_receptions,
            collision_failed_receptions=self.collision_failed_receptions,
            relay_source_dedup_drops=self.relay_source_dedup_drops,
            border_source_dedup_drops=self.border_source_dedup_drops,
            relay_copy_cache_drops=self.relay_copy_cache_drops,
            border_copy_cache_drops=self.border_copy_cache_drops,
            end_device_airtime_s=self.end_device_airtime_total_s,
            end_device_tx_bytes=self.end_device_tx_bytes_total,
        )

    def _schedule_initial_mesh_copies(self, frame: Frame) -> None:
        uplink = prepare_end_device_uplink(frame.raw_application_payload, frame, self.cfg)
        source_key = source_key_from_phy_payload(uplink.phy_payload_bytes)
        receivers = nearest_relays_for_device(self.topology, frame.device_id, self.cfg.network.duplicate_factor)

        fr = self.frame_results[frame.frame_id]
        fr.initial_receivers = receivers
        fr.initial_copies = len(receivers)
        fr.compressed = uplink.compressed
        fr.app_plaintext_bytes = uplink.app_plaintext_len
        fr.frm_payload_ciphertext_bytes = uplink.frm_payload_len
        fr.phy_payload_bytes = uplink.phy_payload_len
        fr.fport = uplink.fport
        fr.oversize_drop = uplink.oversize
        fr.oversize_reason = uplink.oversize_reason

        if uplink.oversize:
            return

        # End Device uplink airtime is recorded as offered airtime. The current
        # model does not simulate ED uplink collisions; it focuses on Mesh flooding.
        # If a frame exceeds configured LoRaWAN FRMPayload limits, it is dropped here.
        ed_air = airtime_s(uplink.phy_payload_len, self.cfg.mesh)
        self.end_device_airtime_total_s += ed_air
        self.end_device_tx_bytes_total += uplink.phy_payload_len

        for rid in receivers:
            copy_id = f"{frame.frame_id}|origin={rid}"
            mesh_copy = MeshCopy(
                frame_id=frame.frame_id,
                source_key=source_key,
                origin_relay_id=rid,
                copy_id=copy_id,
                uplink=uplink,
            )
            self._schedule_broadcast(mesh_copy, rid, frame.gen_time_s + ed_air, hop_count=1)

    def _schedule_broadcast(self, mesh_copy: MeshCopy, sender_id: str, earliest_start_s: float, hop_count: int) -> None:
        candidates = tuple(mesh_candidate_receivers(self.topology, sender_id))
        if not candidates:
            return

        pbytes = packet_bytes(self.cfg.mesh.mesh_overhead_bytes, mesh_copy.uplink.phy_payload_len)
        duration = airtime_s(pbytes, self.cfg.mesh)
        backoff = self.rng.uniform(0.0, self.cfg.mesh.random_backoff_s)
        start_s = earliest_start_s + backoff
        end_s = start_s + duration
        channel = self.rng.randrange(max(1, self.cfg.mesh.channels))

        tx_id = self.next_tx_id
        self.next_tx_id += 1
        tx = Transmission(
            tx_id=tx_id,
            copy=mesh_copy,
            sender_id=sender_id,
            start_s=start_s,
            end_s=end_s,
            channel=channel,
            hop_count=hop_count,
            packet_bytes=pbytes,
            candidate_receivers=candidates,
        )
        self.tx_by_id[tx_id] = tx
        self.transmissions.append(tx)
        heapq.heappush(self.heap, QueueItem(start_s=start_s, tx_id=tx_id))
        for rx in candidates:
            self.receiver_channel_index[(rx, channel)].append(tx_id)

    def _process_transmission(self, tx: Transmission) -> None:
        for receiver_id in tx.candidate_receivers:
            self.attempted_receptions += 1
            if self._has_collision(tx, receiver_id):
                self.collision_failed_receptions += 1
                continue
            self.successful_receptions += 1

            if receiver_id in self.topology.relays:
                self._handle_relay_receive(tx, receiver_id)
            elif receiver_id in self.topology.borders:
                self._handle_border_receive(tx, receiver_id)

    def _has_collision(self, tx: Transmission, receiver_id: str) -> bool:
        for other_id in self.receiver_channel_index.get((receiver_id, tx.channel), []):
            if other_id == tx.tx_id:
                continue
            other = self.tx_by_id[other_id]
            if not _interval_overlap(tx.start_s, tx.end_s, other.start_s, other.end_s):
                continue
            if receiver_can_hear(self.topology, other.sender_id, receiver_id):
                return True
        return False

    def _handle_relay_receive(self, tx: Transmission, relay_id: str) -> None:
        if self.cfg.algorithm.gateway_dedup and self.cfg.algorithm.dedup_at_relay:
            if tx.copy.source_key in self.relay_seen_source[relay_id]:
                self.relay_source_dedup_drops += 1
                return
            self.relay_seen_source[relay_id].add(tx.copy.source_key)
        else:
            if tx.copy.copy_id in self.relay_seen_copy[relay_id]:
                self.relay_copy_cache_drops += 1
                return
            self.relay_seen_copy[relay_id].add(tx.copy.copy_id)

        next_hop = tx.hop_count + 1
        if next_hop > self.cfg.mesh.max_hop_count:
            return
        self._schedule_broadcast(
            mesh_copy=tx.copy,
            sender_id=relay_id,
            earliest_start_s=tx.end_s + self.cfg.mesh.processing_delay_s,
            hop_count=next_hop,
        )

    def _handle_border_receive(self, tx: Transmission, border_id: str) -> None:
        if self.cfg.algorithm.gateway_dedup and self.cfg.algorithm.dedup_at_border:
            if tx.copy.source_key in self.border_seen_source[border_id]:
                self.border_source_dedup_drops += 1
                return
            self.border_seen_source[border_id].add(tx.copy.source_key)
        else:
            if tx.copy.copy_id in self.border_seen_copy[border_id]:
                self.border_copy_cache_drops += 1
                return
            self.border_seen_copy[border_id].add(tx.copy.copy_id)

        gen_time = self.frame_results[tx.copy.frame_id].gen_time_s
        delivery = Delivery(
            frame_id=tx.copy.frame_id,
            source_key=tx.copy.source_key,
            copy_id=tx.copy.copy_id,
            border_id=border_id,
            origin_relay_id=tx.copy.origin_relay_id,
            receive_time_s=tx.end_s,
            hop_count=tx.hop_count,
            delay_s=tx.end_s - gen_time,
            compressed=tx.copy.uplink.compressed,
            packet_bytes=tx.packet_bytes,
            phy_payload_bytes=tx.copy.uplink.phy_payload_len,
            frm_payload_bytes=tx.copy.uplink.frm_payload_len,
        )
        self.deliveries.append(delivery)

        fr = self.frame_results[tx.copy.frame_id]
        fr.border_delivery_count += 1
        if not fr.delivered:
            fr.delivered = True
            fr.first_delivery_time_s = tx.end_s
