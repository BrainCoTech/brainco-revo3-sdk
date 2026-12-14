# Revo 3 W5 指尖视触觉 SDK 1.0.20

[English](README.md) | [简体中文](README.zh.md)

本指南适用于 **Revo 3 UV1、UV3、UV6**（左右手代号 `UVL1`/`UVR1`、`UVL3`/`UVR3`、`UVL6`/`UVR6`）配套交付的独立视触觉指尖（`bcvts-gel` 1.0.20），提供设备发现、标定、图像采集、三维深度重建、marker 跟踪及可选六维力采集说明。请以设备交付清单确认实际安装的指尖模组。

整手控制和主链路数据读取见同仓库的 [Revo 3 整机 Python 示例与安装说明](../../README.zh-CN.md)。

## 平台支持与安装

每个平台仅需一份 wheel，单份 wheel 内置 **CPython 3.9–3.13**（64 位）原生扩展：

| 系统 | CPU 架构 | Python 版本 | Wheel 文件名 |
| --- | --- | --- | --- |
| Windows 10/11 | x64 | 3.9–3.13 | `bcvts_gel-1.0.20-0e701-py3-none-win_amd64.whl` |
| Linux | x86_64 | 3.9–3.13 | `bcvts_gel-1.0.20-0e701-py3-none-linux_x86_64.whl` |

建议新建独立环境，避免 `onnxruntime` 命名空间冲突（Windows 使用 `onnxruntime-directml` 并回退 CPU，Linux 使用 `onnxruntime`）。

在 `python/revo3_fingertip/` 目录执行：

```sh
# 按型号下载或校验本地 ./wheels 中已放置的离线 wheel
python download_revo3_fingertip_sdk.py --model UV1

# 安装本地 wheel（请替换为实际文件名）
python -m pip install ./wheels/bcvts_gel-1.0.20-0e701-py3-none-linux_x86_64.whl
```

也可以在将 wheel 放入 `./wheels` 后，使用 Python 3.10 或更高版本安装 `w5` 可选扩展：

```sh
python -m pip install --find-links ./wheels "..[w5]"
```

如需运行绘图类脚本，可额外安装 `matplotlib>=3.9,<3.11`。

## 运行示例

运行前确保设备未被其他相机程序占用：Windows 需开启相机和桌面应用访问权限；Linux 需具备目标 `/dev/video*` 节点的读写权限，且系统提供 `udevadm`。标定前保持指尖表面无接触。

| 示例 | 作用 |
| --- | --- |
| `examples/example_read_image.py` | 预览原图与校正裁剪图并打印循环帧率，按 Esc 或 `q` 退出 |
| `examples/example_recon3d.py` | 无载荷标定后，实时预览校正图、差分图与深度图 |
| `examples/example_collect_data.py` | 无界面采样，输出时间戳、校正图、深度图、marker 位移及可选六维力 |

在 `python/revo3_fingertip/w5/` 目录执行：

```sh
python examples/example_read_image.py
python examples/example_read_image.py --sn YOUR_SENSOR_SN
python examples/example_collect_data.py --sn YOUR_SENSOR_SN --force-model-path ./models/force/YOUR_SENSOR_SN/YOUR_SENSOR_SN.onnx.enc
```

## 下载六维力模型权重（可选）

使用六维力输出需要为每颗传感器准备对应的标定权重。请使用随设备单独提供的 COS 凭证设置环境变量，并在 `python/revo3_fingertip/w5/` 目录运行 `download_w5_force_model.py`：

```sh
export REVO3_W5_COS_SECRET_ID="..."
export REVO3_W5_COS_SECRET_KEY="..."
export REVO3_W5_COS_REGION="..."
export REVO3_W5_COS_BUCKET="..."
export REVO3_W5_COS_FOLDER="..."  # 可选

python download_w5_force_model.py                      # 自动扫描已连接的 W5 传感器
python download_w5_force_model.py --sn YOUR_SENSOR_SN  # 或显式指定传感器 SN
```

下载结果保存在 `./models/force/<SN>/` 目录下。

## 通过 `revo3-examples` 按需加载

使用 Python 3.10 或更高版本安装上文的 `w5` 可选扩展后，即可使用加载入口。

```python
from revo3_examples.revo3_fingertip import load_fingertip_sdk

sdk = load_fingertip_sdk("UV1")  # 也支持 "w5"、"UVL1"、"UVR3"、"V0W5" 等
finder = sdk.VTSDeviceFinder()
print(finder.get_sns())
```

## 常用 API 与数据通道

| 接口 | 用途 |
| --- | --- |
| `VTSDeviceFinder().get_sns()` | 扫描并返回已连接的 W5 指尖序列号列表 |
| `finder.get_device_by_sn(sn)` | 按序列号获取 `VTSDeviceConfig` |
| `VTSensor(config=config, force_model_path=...)` | 创建传感器实例 |
| `sensor.calibrate()` | 在无载荷状态下完成标定 |
| `sensor.collect_sensor_data(*channels)` | 按需传入 `VTSDataType` 枚举读取字典结果 |
| `sensor.set_log_level(...)` / `set_log_level(...)` | 设置日志级别（默认为 `WARNING`） |
| `sensor.release()` | 释放设备资源，建议在 `finally` 中调用 |

常用 `VTSDataType` 枚举：`TIME_STAMP`、`RAW_IMG`、`WARPED_IMG`、`DIFF_IMG`、`DEPTH_MAP`、`MARKER_IMG`、`MARKER_ORIGIN_VECTOR`、`MARKER_CURRENT_VECTOR`、`MARKER_OFFSET_VECTOR`、`XYZ_VECTOR`、`SLIP_STATE`、`FORCE6D_VECTOR`。

## 许可证

本仓库的示例与下载脚本采用 [MIT 许可证](../LICENSE)。`bcvts_gel` wheel 适用指尖 SDK 各自的发布条款。
