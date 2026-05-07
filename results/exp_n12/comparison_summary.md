# Comparison Summary

| algorithm | records_per_upload | raw_application_payload_bytes_per_uplink | compressed_frame_ratio | application_compression_ratio | mesh_tx_count | mesh_tx_bytes | offered_mesh_airtime_s | pdr_unique_eligible_only | duplicate_uploads | oversize_drops | relay_source_dedup_drops |
|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 12 | 151 | 0.0000 | 0.0000 | 1645 | 292810 | 472.0755 | 0.7000 | 17 | 0 | 0 |
| ed_lzw | 12 | 151 | 1.0000 | 0.1326 | 1685 | 266197 | 431.7914 | 0.7875 | 15 | 0 | 0 |
| gw_dedup | 12 | 151 | 0.0000 | 0.0000 | 1512 | 269136 | 433.9077 | 0.7500 | 0 | 0 | 1353 |
| ed_lzw_gw_dedup | 12 | 151 | 1.0000 | 0.1326 | 1498 | 236660 | 383.8715 | 0.7750 | 0 | 0 | 1437 |