from __future__ import annotations

import random
from typing import List, Tuple

from .config import Config
from .mesh_simulator import MeshSimulator
from .models import Frame, SimulationResult, Topology
from .topology import build_topology
from .traffic import generate_frames


def make_common_topology_and_frames(cfg: Config) -> Tuple[Topology, List[Frame]]:
    topo_rng = random.Random(cfg.simulation.seed)
    topology = build_topology(cfg, topo_rng)
    traffic_rng = random.Random(cfg.simulation.seed + 100_000)
    frames = generate_frames(cfg, topology.devices.keys(), traffic_rng)
    return topology, frames


def run_once(cfg: Config, topology: Topology, frames: List[Frame]) -> SimulationResult:
    tx_rng = random.Random(cfg.simulation.seed + 200_000)
    sim = MeshSimulator(cfg, topology, tx_rng)
    return sim.run(frames)
