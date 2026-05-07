from __future__ import annotations

import math
import random
from typing import Dict, List

from .config import Config
from .models import Position, Topology


def distance(a: Position, b: Position) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def _grid_positions(n: int, width: float, height: float) -> List[Position]:
    if n <= 0:
        return []
    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    xs = [(i + 0.5) * width / cols for i in range(cols)]
    ys = [(j + 0.5) * height / rows for j in range(rows)]
    out: List[Position] = []
    for y in ys:
        for x in xs:
            if len(out) < n:
                out.append(Position(x, y))
    return out


def _random_positions(n: int, width: float, height: float, rng: random.Random) -> List[Position]:
    return [Position(rng.uniform(0, width), rng.uniform(0, height)) for _ in range(n)]


def build_topology(cfg: Config, rng: random.Random) -> Topology:
    net = cfg.network
    if net.relay_layout == "grid":
        relay_pos = _grid_positions(net.num_relays, net.area_width_m, net.area_height_m)
    else:
        relay_pos = _random_positions(net.num_relays, net.area_width_m, net.area_height_m, rng)

    if net.border_layout == "center":
        border_pos = [Position(net.area_width_m / 2.0, net.area_height_m / 2.0) for _ in range(net.num_borders)]
    else:
        border_pos = _random_positions(net.num_borders, net.area_width_m, net.area_height_m, rng)

    device_pos = _random_positions(net.num_devices, net.area_width_m, net.area_height_m, rng)

    relays = {f"R{i}": p for i, p in enumerate(relay_pos)}
    borders = {f"B{i}": p for i, p in enumerate(border_pos)}
    devices = {f"D{i}": p for i, p in enumerate(device_pos)}

    mesh_nodes: Dict[str, Position] = {**relays, **borders}
    relay_neighbors: Dict[str, List[str]] = {rid: [] for rid in relays}
    for rid, rp in relays.items():
        for nid, np in mesh_nodes.items():
            if nid == rid:
                continue
            if distance(rp, np) <= net.relay_comm_range_m:
                relay_neighbors[rid].append(nid)

    return Topology(relays=relays, borders=borders, devices=devices, relay_neighbors=relay_neighbors)


def nearest_relays_for_device(topology: Topology, device_id: str, k: int) -> List[str]:
    dp = topology.devices[device_id]
    relays = sorted(topology.relays.keys(), key=lambda rid: distance(dp, topology.relays[rid]))
    return relays[: max(1, min(k, len(relays)))]


def mesh_candidate_receivers(topology: Topology, sender_id: str) -> List[str]:
    if sender_id in topology.relays:
        return list(topology.relay_neighbors.get(sender_id, []))
    return []


def receiver_can_hear(topology: Topology, sender_id: str, receiver_id: str) -> bool:
    if sender_id in topology.relays:
        return receiver_id in topology.relay_neighbors.get(sender_id, [])
    return False
