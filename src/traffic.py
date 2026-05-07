from __future__ import annotations

import random
from typing import Iterable, List

from .config import Config, effective_upload_interval_s, raw_application_payload_len
from .models import Frame
from .payload_codec import build_application_payload


def generate_frames(cfg: Config, device_ids: Iterable[str], rng: random.Random) -> List[Frame]:
    frames: List[Frame] = []
    interval = effective_upload_interval_s(cfg)
    jitter = cfg.traffic.jitter_s
    expected_len = raw_application_payload_len(cfg.payload.records_per_upload)

    for dev in sorted(device_ids):
        t = rng.uniform(0.0, interval) if cfg.traffic.random_initial_offset else 0.0
        seq = 0
        while t < cfg.simulation.duration_s:
            app_payload = build_application_payload(
                device_id=dev,
                seq=seq,
                gen_time_s=t,
                rng=rng,
                mode=cfg.payload.mode,
                records_per_upload=cfg.payload.records_per_upload,
                sampling_interval_s=cfg.payload.sampling_interval_s,
            )
            if len(app_payload) != expected_len:
                raise ValueError(f"Expected raw application payload {expected_len} bytes, got {len(app_payload)}")
            frames.append(
                Frame(
                    frame_id=f"{dev}-{seq}",
                    device_id=dev,
                    seq=seq,
                    gen_time_s=t,
                    raw_application_payload=app_payload,
                )
            )
            dt = interval + (rng.uniform(-jitter, jitter) if jitter > 0 else 0.0)
            t += max(0.1, dt)
            seq += 1

    frames.sort(key=lambda f: f.gen_time_s)
    return frames
