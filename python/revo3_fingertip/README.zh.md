# Revo 3 指尖视触觉 SDK

[English](README.md) | [简体中文](README.zh.md)

本目录作为 Revo 3 独立视触觉指尖的统一入口。请以设备交付清单确认实际安装的指尖模组。

整手控制和主链路数据读取见同仓库的 [Revo 3 整机 Python 示例与安装说明](../README.zh-CN.md)。

| 指尖方案 | 整手型号 | 左右手代号 | 拓扑代号 | SDK 包与版本 | 使用指南 |
| --- | --- | --- | --- | --- | --- |
| **W5**（方案 1） | `UV1`、`UV3`、`UV6` | `UVL1`／`UVR1`、`UVL3`／`UVR3`、`UVL6`／`UVR6` | `V1W5`、`V2W5`、`V0W5` | `bcvts-gel` 1.0.20 | [W5 使用指南](w5/README.zh.md) |
| **W6**（方案 2） | `UV2`、`UV4`、`UV5` | `UVL2`／`UVR2`、`UVL4`／`UVR4`、`UVL5`／`UVR5` | `V1W6`、`V2W6`、`V0W6` | `bcvts-gel2` 2.3.2 | [W6 使用指南](w6/README.zh.md) |

## 统一下载脚本

在 `python/revo3_fingertip/` 目录使用统一下载脚本，按整手型号（`--model`）或方案代号（`--option`）下载／校验对应 wheel：

```sh
python download_revo3_fingertip_sdk.py --model UV1   # W5（bcvts-gel 1.0.20）
python download_revo3_fingertip_sdk.py --model UV2   # W6（bcvts-gel2 2.3.2）
sh download_revo3_fingertip_sdk.sh --option w6
```

`--list` 列出可用包，`--wheel 文件名` 为目标机器下载指定包，`--option <w5|w6> --all` 下载对应方案的全部平台包。

## 按需懒加载入口

在 Python 中可通过 `revo3_fingertip` 按型号、SKU、拓扑代号、方案或包含 `UVL1`–`UVR6` 的整机序列号按需懒加载，避免强行导入未安装的后端：

```python
from revo3_fingertip import detect_fingertip_sdk, load_fingertip_sdk

sdk = load_fingertip_sdk("UV2")  # 也支持 "w5"、"UV1"、"V1W5" 或含 UVL1-UVR6 的整机序列号

# 或在已安装的后端中按已连接的指尖传感器序列号自动识别
option, sdk, sensor_sn = detect_fingertip_sdk()  # 或 detect_fingertip_sdk("YOUR_SENSOR_SN")
```

将对应 wheel 放到 `./wheels` 后，也可以通过 `python/pyproject.toml` 的可选扩展安装：

```sh
python -m pip install --find-links ./wheels "..[w5]"      # W5
python -m pip install --find-links ./wheels "..[w6-viz]"  # W6（含 viz）
```

若通过 `python/pyproject.toml` 安装了 `revo3-examples` 包，也可使用 `from revo3_examples.revo3_fingertip import load_fingertip_sdk`。

## 目录结构

- `w5/` — [W5 使用指南](w5/README.zh.md) 与示例（`bcvts-gel` 1.0.20，适用于 `UV1`、`UV3`、`UV6`）
- `w6/` — [W6 使用指南](w6/README.zh.md) 与示例（`bcvts-gel2` 2.3.2，适用于 `UV2`、`UV4`、`UV5`）

## 许可证

本目录的下载脚本和示例采用 [MIT 许可证](LICENSE)。脚本下载的各指尖 wheel 适用其各自的发布条款。
