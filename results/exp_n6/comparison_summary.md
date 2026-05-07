# Comparison Summary

| algorithm | records_per_upload | raw_application_payload_bytes_per_uplink | compressed_frame_ratio | application_compression_ratio | mesh_tx_count | mesh_tx_bytes | offered_mesh_airtime_s | pdr_unique_eligible_only | duplicate_uploads | oversize_drops | relay_source_dedup_drops |
|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 6 | 79 | 0.0000 | 0.0000 | 3019 | 320014 | 541.7777 | 0.6842 | 23 | 0 | 0 |
| ed_lzw | 6 | 79 | 1.0000 | 0.0261 | 3019 | 313754 | 540.6410 | 0.6842 | 20 | 0 | 0 |
| gw_dedup | 6 | 79 | 0.0000 | 0.0000 | 2663 | 282278 | 477.8913 | 0.7303 | 0 | 0 | 2438 |
| ed_lzw_gw_dedup | 6 | 79 | 1.0000 | 0.0261 | 2663 | 276780 | 477.0107 | 0.7171 | 0 | 0 | 2474 |