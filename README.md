# End-Device LZW-before-encryption + Gateway Dedup LoRa Mesh Simulator

本工程用于毕业设计的软件仿真实验，修正了 LoRaWAN 数据结构与压缩时序：

```text
End Device 应用层明文数据
    ↓  LZW 只在这里运行
可选 LZW 压缩后的应用层明文
    ↓  LoRaWAN 加密
FRMPayload 字段中的密文
    ↓  加上 MHDR / FHDR / FPort / MIC
完整 LoRaWAN PHYPayload
    ↓
多个 Relay Gateway 接收并进入 Mesh flooding
    ↓  Gateway 只做 PHYPayload 指纹去重，不做 LZW
Border Gateway 去重后上传
```

也就是说：**LZW 压缩的对象不是完整 LoRaWAN PHYPayload，而是 End Device 侧、LoRaWAN 加密前的应用层明文字节。Gateway 看不到这部分明文，只能看到加密后的 FRMPayload 和完整 PHYPayload。**

## 1. LoRaWAN 上行结构建模

本工程建模的 LoRaWAN Data Up 结构是：

```text
PHYPayload = MHDR | MACPayload | MIC
MACPayload = FHDR | FPort | FRMPayload
FHDR       = DevAddr | FCtrl | FCnt | FOpts
```

默认 `FOpts=0`，所以完整 PHYPayload 长度为：

```text
PHYPayload_len = 1 + 7 + 1 + FRMPayload_len + 4
               = FRMPayload_len + 13
```

其中：

```text
MHDR: 1 byte
FHDR: 7 + FOptsLen bytes
FPort: 1 byte
FRMPayload: 加密后的应用数据，长度等于加密前应用明文长度
MIC: 4 bytes
```

代码位置：

```text
src/payload_codec.py
  prepare_end_device_uplink(...)
  build_lorawan_phy_payload(...)
```

注意：代码中的加密是确定性 XOR 伪加密，只用于网络层仿真。它不实现真实 LoRaWAN AES，但保留了仿真所需的关键性质：密文长度等于明文长度，同一包被多个 Relay 收到时字节完全相同，Gateway 无法利用明文字段。

## 2. n 次累积后的应用层明文长度

你原来给出的 79 字节是 n=6 的特殊情况。工程现在支持任意 n 次累积。

```text
整体时间戳：4 字节
第 1 条记录：温度2 + 湿度2 + 光照2 + 电压1 + 纬度4 + 经度4 = 15 字节
第 2~n 条记录：温度2 + 湿度2 + 光照2 + 电压1 + 纬度Delta2 + 经度Delta2 + 时间偏移1 = 12 字节 × (n-1)
```

因此：

```text
raw_application_payload_len = 4 + 15 + 12 × (n - 1) = 12n + 7 bytes
```

当 `n=6`：

```text
12 × 6 + 7 = 79 bytes
```

代码位置：

```text
src/payload_codec.py
  build_application_payload(...)
```

配置位置：

```yaml
payload:
  records_per_upload: 6
  sampling_interval_s: 10
  upload_interval_s: 0
```

`upload_interval_s=0` 表示自动使用：

```text
upload_interval = records_per_upload × sampling_interval_s
```

所以 `n=6` 时是 60 秒上传一次，`n=12` 时是 120 秒上传一次。

## 3. 四组算法

运行 `run_compare.py` 时默认比较四组：

| 算法名 | End Device LZW | Gateway 去重 | 作用 |
|---|---:|---:|---|
| `baseline` | 否 | 否 | 原始 Mesh flooding 对照组 |
| `ed_lzw` | 是 | 否 | 只验证 End Device 侧 LZW 对应用明文长度、PHYPayload 长度和 airtime 的影响 |
| `gw_dedup` | 否 | 是 | 只验证 Gateway 同源去重对 flooding 冗余的抑制 |
| `ed_lzw_gw_dedup` | 是 | 是 | 最终方案 |

## 4. LZW 与加密的时间关系

正确顺序是：

```text
采样数据打包为 raw_application_payload
    ↓
End Device 判断是否启用 LZW
    ↓
如果 LZW 有收益：app_plaintext = LZW(raw_application_payload)
如果 LZW 无收益：app_plaintext = raw_application_payload
    ↓
LoRaWAN 将 app_plaintext 加密成 FRMPayload 字段
    ↓
构造完整 PHYPayload
    ↓
Gateway 接收 PHYPayload
```

因此：

```text
LZW 压缩对象：加密前的应用层明文。
LoRaWAN FRMPayload：加密后的应用数据字段。
Gateway 去重对象：完整 PHYPayload 的 hash。
```

默认用不同 FPort 表示压缩/未压缩：

```yaml
payload:
  compression_indicator: "fport"
  fport_uncompressed: 2
  fport_compressed: 10
```

这样不会额外增加 FRMPayload 字节。如果你想把压缩标记放进加密前应用数据里，可以改成：

```bash
python run_compare.py --config config/default.yaml --output results/header_lz --save-details \
  --set payload.compression_indicator=header \
  --set payload.app_compression_header_bytes=2
```

## 5. LoRa 参数与 airtime

默认使用 LoRa time-on-air 公式：

```yaml
mesh:
  airtime_model: "lora"
  lora_spreading_factor: 7
  lora_bandwidth_hz: 125000.0
  lora_coding_rate: 1
```

名义速率：

```text
Rb = SF × BW / 2^SF × 4/(4+CR)
Rb = 7 × 125000 / 128 × 4/5
Rb = 5468.75 bps ≈ 5.47 kbps
```

Time-on-air 公式位置：

```text
src/airtime.py
```

End Device 上行 airtime 使用：

```text
PL = LoRaWAN PHYPayload length
```

Mesh 转发 airtime 使用：

```text
PL = mesh_overhead_bytes + LoRaWAN PHYPayload length
```

默认 Mesh 封装开销：

```yaml
mesh:
  mesh_overhead_bytes: 14
```

## 6. 安装

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 7. 默认运行

```bash
python run_compare.py --config config/default.yaml --output results/compare_default --save-details
```

输出：

```text
results/compare_default/
├── comparison.csv
├── comparison_summary.md
├── compare_mesh_tx_count.png
├── compare_mesh_tx_bytes.png
├── compare_offered_mesh_airtime_s.png
├── compare_total_radio_airtime_s.png
├── compare_pdr_unique_eligible_only.png
├── compare_duplicate_uploads.png
├── compare_avg_first_delivery_delay_s.png
├── compare_application_compression_ratio.png
├── baseline/
├── ed_lzw/
├── gw_dedup/
└── ed_lzw_gw_dedup/
```

每个算法目录包含：

```text
summary.json          汇总指标
metrics.csv           单行指标，适合论文制表
frames.csv            每个 End Device 原始帧的投递结果
transmissions.csv     每次 Mesh 广播记录
deliveries.csv        Border Gateway 接收并接受的记录
```

## 8. 关键配置

```yaml
payload:
  mode: "forest_n"
  sampling_interval_s: 10
  records_per_upload: 6
  upload_interval_s: 0
  fopts_bytes: 0
  fport_uncompressed: 2
  fport_compressed: 10
  compression_indicator: "fport"
  max_frmpayload_bytes: 222
  enforce_max_frmpayload: true
```

`max_frmpayload_bytes` 是区域和 DR 相关参数。默认 222 是为了让 SF7/BW125kHz 的实验有一个合理上限；如果你实际采用的地区或 LoRaWAN 区域参数不同，应按目标区域修改。

## 9. 推荐实验

### 9.1 默认 n=6 对比

```bash
python run_compare.py --config config/default.yaml --output results/exp1_n6 --save-details
```

重点看：

```text
results/exp1_n6/comparison.csv
```

### 9.2 累积次数 n 的影响

```bash
python -m src.sweep \
  --config config/default.yaml \
  --output results/exp2_n_sweep \
  --duplicate-factors 4 \
  --num-devices 50 \
  --records-per-upload 3,6,9,12,15,18 \
  --payload-modes forest_n \
  --seeds 1,2,3
```

这个实验用于证明：

```text
n 越大，单包应用明文越长，LZW 更可能出现压缩收益；
但 n 过大可能超过 max_frmpayload_bytes，因此存在最佳累积窗口。
```

### 9.3 重复接收因子 duplicate_factor 的影响

```bash
python -m src.sweep \
  --config config/default.yaml \
  --output results/exp3_dup_sweep \
  --duplicate-factors 1,2,3,4,5 \
  --num-devices 50 \
  --records-per-upload 6 \
  --payload-modes forest_n \
  --seeds 1,2,3
```

这个实验用于证明：

```text
duplicate_factor 越大，原始 Mesh 同源副本越多，Gateway 去重收益越明显。
```

### 9.4 随机应用数据对 LZW 的影响

```bash
python run_compare.py \
  --config config/default.yaml \
  --output results/exp4_random_n6 \
  --save-details \
  --set payload.mode=random_n
```

这个实验用于说明：

```text
当应用层明文接近随机时，LZW 压缩收益会下降；
但 Gateway PHYPayload 去重仍能抑制 Mesh flooding 冗余。
```

## 10. 重点指标

在 `comparison.csv` 中重点看这些字段：

| 字段 | 含义 | 趋势 |
|---|---|---|
| `raw_application_payload_bytes_per_uplink` | 每次上传的加密前应用明文长度，n=6 时为 79 | 随 n 增大 |
| `application_compression_ratio` | LZW 对加密前应用明文的压缩率 | 越大越好 |
| `app_plaintext_bytes_total_after_lzw_before_encryption` | LZW 后、加密前的应用数据总字节数 | 越小越好 |
| `frm_payload_ciphertext_bytes_total` | 加密后的 FRMPayload 字节数 | 等于加密前 app_plaintext 总长度 |
| `lorawan_phy_payload_bytes_total` | 完整 LoRaWAN PHYPayload 总字节数 | 越小越好 |
| `end_device_airtime_s` | End Device 上行 airtime | 越小越好 |
| `mesh_tx_count` | Mesh 总转发次数 | 越小越好 |
| `mesh_tx_bytes` | Mesh 总转发字节数 | 越小越好 |
| `offered_mesh_airtime_s` | Mesh 总 airtime | 越小越好 |
| `total_radio_airtime_s` | End Device + Mesh 总 airtime | 越小越好 |
| `pdr_unique_eligible_only` | 未超长帧中的唯一投递率 | 越大越好 |
| `duplicate_uploads` | Border 重复上传数 | 越小越好 |
| `oversize_drops` | 因 FRMPayload 超过上限而无法发送的帧数 | 越小越好 |

## 11. 论文表述建议

可以这样描述：

```text
本文将 LZW 压缩部署在 End Device 应用层，压缩对象为 LoRaWAN 加密前的应用层明文数据。压缩完成后，LoRaWAN 协议对压缩结果进行加密，形成 FRMPayload 字段，并进一步构造包含 MHDR、FHDR、FPort 和 MIC 的完整 PHYPayload。Relay Gateway 和 Border Gateway 均不执行 LZW，也无法读取应用层明文；网关侧仅对完整 PHYPayload 计算轻量级指纹，实现同源重复包抑制。
```

然后说明 n 的设计：

```text
为提高 LZW 对短二进制传感器数据的压缩效果，End Device 不再固定 6 次采样后上传，而是支持累积 n 次采样后统一上报。n 次采样的明文应用负载长度为 12n+7 字节。通过对不同 n 值进行仿真，可以分析压缩效率、PHYPayload 长度、LoRa airtime 与 FRMPayload 最大长度约束之间的折中关系。
```
