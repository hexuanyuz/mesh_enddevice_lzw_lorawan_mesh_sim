# 算法设计说明

## 1. LZW 运行位置

本工程把 LZW 放在 **End Device 应用层**，并且明确它发生在 LoRaWAN 加密之前：

```text
传感器采样 → n 条记录攒包 → raw_application_payload → LZW → LoRaWAN 加密 → FRMPayload 密文 → PHYPayload → Gateway
```

因此，LZW 压缩对象是：

```text
加密前的应用层明文数据，不是完整 PHYPayload，也不是加密后的 FRMPayload。
```

Gateway 不能解压，也不需要知道应用层格式。

## 2. n 次累积模型

n 次累积后的明文应用负载长度：

```text
4 + 15 + (n-1)*12 = 12n + 7 bytes
```

n=6 时是 79 bytes。

增大 n 的意义：

1. 单个应用 payload 更长，LZW 字典更容易捕捉重复模式；
2. 上传频率降低，End Device 发送次数减少；
3. 但过大的 n 可能超过区域/DR 对 FRMPayload 的最大长度限制；
4. 因此需要通过仿真寻找压缩率、airtime、PDR 和最大载荷约束之间的折中。

## 3. LoRaWAN 封装建模

工程建模：

```text
PHYPayload = MHDR | FHDR | FPort | encrypted FRMPayload | MIC
FHDR = DevAddr | FCtrl | FCnt | FOpts
```

默认 FOpts=0，因此：

```text
LoRaWAN overhead = 1 + 7 + 1 + 4 = 13 bytes
PHYPayload_len = encrypted_FRMPayload_len + 13
```

## 4. Gateway 去重

Gateway 去重使用：

```text
source_key = FNV1a64(complete LoRaWAN PHYPayload)
```

同一个 End Device 上行被多个 Relay 接收时，它们看到的 PHYPayload 完全一致，因此 source_key 相同。

Relay Gateway：

```text
如果本 Relay 已经转发过同一个 source_key，则丢弃；否则继续 flooding。
```

Border Gateway：

```text
如果本 Border 已经上传过同一个 source_key，则丢弃；否则上传。
```

## 5. 四组实验

```text
baseline：原始 Mesh flooding，不压缩、不按 source_key 去重。
ed_lzw：End Device 侧 LZW，不做 Gateway source_key 去重。
gw_dedup：End Device 不压缩，Gateway 做 source_key 去重。
ed_lzw_gw_dedup：最终算法，同时启用 End Device LZW 与 Gateway 去重。
```

## 6. 真实性与限制

更接近真实的部分：

1. 区分 raw application payload、encrypted FRMPayload 和 complete PHYPayload；
2. LZW 在加密前运行；
3. Gateway 只看密文 PHYPayload；
4. LoRa airtime 使用 SF/BW/CR 公式；
5. Mesh 转发时包含 14-byte Mesh 封装开销。

仍然简化的部分：

1. LoRaWAN 加密用确定性伪加密代替 AES；
2. 没有模拟 ADR、真实接收灵敏度、RSSI/SNR、捕获效应和路径损耗；
3. End Device 到 Relay 的多网关接收通过 duplicate_factor 抽象；
4. 主要用于比较算法相对性能，而不是预测真实部署的绝对误码率。
