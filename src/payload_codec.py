from __future__ import annotations

import random
import struct

from .config import Config, raw_application_payload_len
from .lzw import compress
from .models import Frame, UplinkPayload


def fnv1a64(data: bytes) -> int:
    h = 0xCBF29CE484222325
    for b in data:
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def _device_index(device_id: str) -> int:
    digits = "".join(ch for ch in device_id if ch.isdigit())
    return int(digits or 0)


def expected_raw_application_len(records_per_upload: int) -> int:
    return raw_application_payload_len(records_per_upload)


def build_application_payload(
    device_id: str,
    seq: int,
    gen_time_s: float,
    rng: random.Random,
    mode: str,
    records_per_upload: int,
    sampling_interval_s: int,
) -> bytes:
    """Build the pre-encryption application payload accumulated by the End Device.

    User's n=6 layout is a special case:
      4-byte overall timestamp
      first record: temp2 + hum2 + light2 + voltage1 + lat4 + lon4 = 15 bytes
      next records: temp2 + hum2 + light2 + voltage1 + lat_delta2 + lon_delta2 + time_offset1 = 12 bytes each

    For n accumulated samples, length = 4 + 15 + (n-1)*12 = 12n + 7 bytes.
    This function returns plaintext application bytes, before LoRaWAN FRMPayload encryption.
    """
    if records_per_upload <= 0:
        raise ValueError("records_per_upload must be positive")
    target_len = expected_raw_application_len(records_per_upload)

    if mode == "random_n":
        return bytes(rng.getrandbits(8) for _ in range(target_len))
    if mode == "pattern_n":
        # Highly repetitive sanity-test data. Useful to prove the LZW implementation works.
        base = (b"TEMP=2300;HUM=6200;LUX=1200;V=37;" * ((target_len // 34) + 2))[:target_len]
        return bytes((b + (seq % 3)) & 0xFF for b in base)

    # forest_n: compact binary environmental samples with slow temporal variation.
    didx = _device_index(device_id)
    timestamp = int(gen_time_s)

    # Fixed location per device, tiny deltas inside the aggregated packet.
    base_lat = int((38.0000000 + didx * 0.00035) * 10_000_000)
    base_lon = int((-121.0000000 - didx * 0.00035) * 10_000_000)

    # Unit conventions:
    # temp: centi-degree Celsius, signed int16
    # humidity: centi-percent, uint16
    # light: lux, uint16
    # voltage: compact uint8 battery index, e.g. 37 means 3.7 V.
    temp0 = 2300 + (didx % 9) * 7 + (seq % 6)
    hum0 = 6200 + (didx % 13) * 11 + (seq % 5)
    light0 = 1200 + (seq % 20) * 3 + (didx % 7)
    voltage0 = 37 - min(seq // 200, 5)

    buf = bytearray()
    buf.extend(struct.pack(">I", timestamp))
    buf.extend(struct.pack(">hHHBii", temp0, hum0, light0, voltage0, base_lat, base_lon))

    for i in range(1, records_per_upload):
        temp = temp0 + (i % 3) - 1
        hum = hum0 + (i % 4) - 2
        light = light0 + i * 2
        voltage = voltage0
        # Delta is relative to the first location sample.
        lat_delta = max(-32768, min(32767, i))
        lon_delta = max(-32768, min(32767, -i))
        time_offset = min(255, i * int(sampling_interval_s))
        buf.extend(struct.pack(">hHHBhhB", temp, hum, light, voltage, lat_delta, lon_delta, time_offset))

    if len(buf) != target_len:
        raise AssertionError(f"Application payload must be {target_len} bytes, got {len(buf)}")
    return bytes(buf)


def prepare_end_device_uplink(raw_application_payload: bytes, frame: Frame, cfg: Config) -> UplinkPayload:
    """LZW, then LoRaWAN encryption/PHYPayload construction.

    Correct order modeled here:
      1) End Device application builds plaintext application payload.
      2) Optional End Device LZW compresses this plaintext application payload.
      3) LoRaWAN encrypts the resulting bytes into the FRMPayload field.
      4) End Device builds PHYPayload = MHDR | FHDR | FPort | encrypted FRMPayload | MIC.
      5) Gateways only see PHYPayload and can only hash/deduplicate it; they do not run LZW.

    Encryption is simulated with a deterministic XOR stream, not real LoRaWAN AES. It preserves
    the key properties needed for this network-layer simulator: ciphertext length equals plaintext
    length, ciphertext looks different from plaintext, and duplicate receivers see identical bytes.
    """
    app_plaintext = raw_application_payload
    compressed = False
    algorithm = "raw"
    compression_indicator = "none"

    if cfg.algorithm.end_device_lzw and len(raw_application_payload) >= cfg.algorithm.lzw_min_payload_bytes:
        body = compress(raw_application_payload)
        candidate = body
        header_len = int(cfg.payload.app_compression_header_bytes)
        if cfg.payload.compression_indicator == "header":
            marker = b"LZ" if header_len == 2 else bytes([0xA5] * max(0, header_len))
            candidate = marker + body
        # If compression_indicator == fport, the FPort value signals compression, so no extra bytes.
        gain = 1.0 - (len(candidate) / len(raw_application_payload))
        if len(candidate) < len(raw_application_payload) and gain >= cfg.algorithm.lzw_min_gain_ratio:
            app_plaintext = candidate
            compressed = True
            algorithm = "lzw"
            compression_indicator = cfg.payload.compression_indicator

    fport = cfg.payload.fport_compressed if compressed else cfg.payload.fport_uncompressed
    frm_ciphertext = encrypt_frmpayload_simulated(app_plaintext, frame, fport)
    phy = build_lorawan_phy_payload(frame, frm_ciphertext, fport, cfg)
    overhead = len(phy) - len(frm_ciphertext)

    oversize = False
    reason = ""
    if cfg.payload.enforce_max_frmpayload and len(frm_ciphertext) > cfg.payload.max_frmpayload_bytes:
        oversize = True
        reason = (
            f"FRMPayload {len(frm_ciphertext)} bytes exceeds configured max "
            f"{cfg.payload.max_frmpayload_bytes} bytes"
        )

    return UplinkPayload(
        raw_application_payload_bytes=raw_application_payload,
        app_plaintext_bytes=app_plaintext,
        frm_payload_ciphertext_bytes=frm_ciphertext,
        phy_payload_bytes=phy,
        raw_application_len=len(raw_application_payload),
        app_plaintext_len=len(app_plaintext),
        frm_payload_len=len(frm_ciphertext),
        phy_payload_len=len(phy),
        compressed=compressed,
        algorithm=algorithm,
        compression_indicator=compression_indicator,
        fport=fport,
        lorawan_overhead_len=overhead,
        oversize=oversize,
        oversize_reason=reason,
    )


def encrypt_frmpayload_simulated(app_plaintext: bytes, frame: Frame, fport: int) -> bytes:
    """Deterministic pseudo-encryption for simulation.

    This is not AES and should not be used for security. It is intentionally simple,
    because the simulator only needs length preservation and deterministic duplicate bytes.
    """
    seed = fnv1a64(frame.device_id.encode("utf-8") + frame.seq.to_bytes(4, "little") + bytes([fport]))
    rnd = random.Random(seed)
    return bytes(b ^ rnd.randrange(0, 256) for b in app_plaintext)


def build_lorawan_phy_payload(frame: Frame, frm_payload_ciphertext: bytes, fport: int, cfg: Config) -> bytes:
    """Build a deterministic simulated LoRaWAN uplink PHYPayload.

    Data message structure modeled:
      PHYPayload = MHDR | MACPayload | MIC
      MACPayload = FHDR | FPort | FRMPayload
      FHDR = DevAddr | FCtrl | FCnt | FOpts

    Default overhead with FOpts=0 is 13 bytes:
      MHDR 1 + FHDR 7 + FPort 1 + MIC 4.
    """
    dev_i = _device_index(frame.device_id)
    mhdr = b"\x40"  # Unconfirmed Data Up, LoRaWAN major version bits 0.
    devaddr = (0x26000000 + dev_i).to_bytes(4, "little")
    fopts_len = int(cfg.payload.fopts_bytes)
    if not 0 <= fopts_len <= 15:
        raise ValueError("LoRaWAN FOpts length must be between 0 and 15 bytes")
    fctrl = bytes([fopts_len & 0x0F])
    fcnt = (frame.seq & 0xFFFF).to_bytes(2, "little")
    fopts = bytes([0x00] * fopts_len)
    fhdr = devaddr + fctrl + fcnt + fopts
    fport_b = bytes([fport & 0xFF])

    mac_payload_without_mic = fhdr + fport_b + frm_payload_ciphertext
    msg_no_mic = mhdr + mac_payload_without_mic
    mic = fnv1a64(msg_no_mic).to_bytes(8, "little")[:4]
    return msg_no_mic + mic


def source_key_from_phy_payload(phy_payload: bytes) -> str:
    return f"{fnv1a64(phy_payload):016x}"
