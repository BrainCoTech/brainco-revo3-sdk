# Revo 3 W6 指尖视触觉 SDK 2.3.2

[English](README.md) | [简体中文](README.zh.md)

适用于配套交付此指尖模组的 **Revo 3 UV2、UV4、UV5**（`bcvts-gel2` 2.3.2）。对应的左右手版本代号为 `UVL2`／`UVR2`、`UVL4`／`UVR4`、`UVL5`／`UVR5`。请以设备交付清单确认实际安装的指尖模组。

整手控制和主链路数据读取见同仓库的 [Revo 3 整机 Python 示例与安装说明](../../README.zh-CN.md)，使用整机 SDK。

## 下载并安装

在 `python/revo3_fingertip/` 目录执行以下命令。用准备安装 SDK 的 **64 位 CPython** 运行下载脚本。脚本会根据系统、架构和 Python 版本选择 wheel，并核对 SHA-256。Linux 要求 glibc 2.31 或更新版本。

| 系统 | CPU 架构 | Python 版本 |
| --- | --- | --- |
| Windows | x64 | 3.9、3.10、3.12 |
| Linux | x64 | 3.9、3.10、3.12 |
| Linux | arm64 | 3.10 |

Linux 可用 Shell 入口。它使用当前环境的 Python，也可用 `PYTHON` 指定目标解释器。

```sh
sh download_revo3_fingertip_sdk.sh --option w6
```

Windows PowerShell 可直接运行 Python 脚本。例如，Windows x64、Python 3.10：

```text
python download_revo3_fingertip_sdk.py --model UV2
python -m pip install ./wheels/bcvts_gel2-2.3.2-cp310-cp310-win_amd64.whl
```

运行可视化示例时，安装同一个 wheel 的 `viz` 扩展（使用 Python 3.10 或更高版本时，也可在 `python/revo3_fingertip/` 执行 `python -m pip install --find-links ./wheels "..[w6-viz]"`）：

```text
python -m pip install "./wheels/bcvts_gel2-2.3.2-cp310-cp310-win_amd64.whl[viz]"
```

下载后按脚本打印的文件名替换命令中的 wheel 路径。`--list` 列出所有包，`--wheel 文件名` 为另一台机器下载指定包，`--option w6 --all` 下载全部 7 个 W6 包。离线安装前请备好目标平台的 wheel 和依赖包。如需运行完整可视化示例，也请备好 `viz` 依赖。

## 运行示例

连接独立指尖传感器，确保当前用户有摄像头访问权限。有多个传感器时，使用 `--serial 序列号` 选择目标设备。开始标定前让指尖接触面保持无载荷。

| 示例 | 作用 | 依赖 |
| --- | --- | --- |
| `examples/example_local_basic.py` | 显示校正图像并打印帧率，按 Esc 或小写 q 退出 | 基础 wheel |
| `examples/example_local.py` | 显示实时图像、深度、标记位移和可用的力数据 | `viz` |
| `examples/example_solver_basic.py` | 从连接的设备导出临时配置，无载荷标定后轻触指尖，按 Enter 采集并将差分图保存为当前目录的 `diff.png` | 基础 wheel |
| `examples/example_solver.py` | 将采集的图像送入独立 Solver，实时显示解算结果 | `viz` |

在 `python/revo3_fingertip/w6/` 目录执行：

```text
python examples/example_local_basic.py
python examples/example_local_basic.py --serial YOUR_SENSOR_SERIAL
```

基础采集示例打印的 FPS 是取图和界面刷新的循环帧率。力和力矩输出取决于设备配置和对应的标定数据。完整示例在这类输出缺失时仍显示图像。Solver 示例从当前设备导出配置，使用同一个设备的无载荷参考帧进行标定。

## 通过 `revo3-examples` 按需加载

使用 Python 3.10 或更高版本安装上文的 `w6-viz` 可选扩展后，即可使用加载入口。只需基础 wheel 和加载入口时，在 `python/revo3_fingertip/` 执行 `python -m pip install --find-links ./wheels "..[w6]"`。

```python
from revo3_examples.revo3_fingertip import load_fingertip_sdk

sdk = load_fingertip_sdk("UV2")  # 也支持 "w6"、"UVL4"、"UVR5"、"V0W6" 等
print(sdk.Sensor.scanSerialNumber())
```

## 离线解算已保存的图像

设备连接时，用已标定的 `sensor` 导出运行配置。

```python
sensor.exportRuntimeConfig(save_dir="runtime")
```

截取同一只指尖的无载荷参考图和待解算图，分别保存为 `reference.png` 和 `frame.png`。将下例中的 `runtime_YOUR_SENSOR_SERIAL` 替换为实际导出的名称。下面使用原始图像解算并打印深度数组的形状和类型，运行时可以断开传感器。

```python
import cv2
from bcvts_gel2 import Sensor

reference = cv2.imread("reference.png")
frame = cv2.imread("frame.png")
if reference is None or frame is None:
    raise OSError("Could not read reference.png or frame.png")

solver = Sensor.createSolver("runtime/runtime_YOUR_SENSOR_SERIAL")
try:
    solver.calibrateSensor(raw_image=reference)
    depth = solver.selectSensorInfo(Sensor.OutputType.Depth, raw_image=frame)
    print(depth.shape, depth.dtype)
finally:
    solver.release()
```

OpenCV 默认以 BGR 格式读取彩色图像。若两张图均已校正，把两处 `raw_image=` 改为 `rectify_image=`。每次调用只传入一种图像。

## 常用 API

| API | 用途 |
| --- | --- |
| `Sensor.scanSerialNumber()` | 扫描设备，返回序列号与摄像头编号的映射 |
| `Sensor.create(cam_id=serial)` | 按序列号建立连接 |
| `sensor.calibrateSensor()` | 用当前无载荷状态建立参考 |
| `sensor.selectSensorInfo(...)` | 读取一帧的所需输出，例如 `Sensor.OutputType.Rectify` 或 `Sensor.OutputType.TimeStamp` |
| `sensor.exportRuntimeConfig(save_dir=...)` | 为当前设备导出 Solver 运行配置 |
| `Sensor.createSolver(runtime_path)` | 用导出的配置建立 Solver |
| `solver.calibrateSensor(rectify_image=reference)` | 用同一设备的无载荷校正图像标定 Solver |
| `solver.selectSensorInfo(..., rectify_image=frame)` | 解算校正图像；原始图像使用 `raw_image` 参数 |
| `sensor.release()`、`solver.release()` | 释放资源；建议在 `finally` 中执行 |

## 常见问题

- 找不到设备时，检查数据线、系统摄像头权限，以及其他程序是否占用设备。
- Linux 无法打开窗口时，检查桌面环境与 OpenCV 所需的系统运行库。界面示例需要可用的图形会话。

### Windows 出现 `WinError 1114`

该错误表示 DLL 初始化失败。较旧的 Visual C++ 运行库是已知原因之一。

1. 安装或修复微软的 [Visual C++ x64 运行库](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/#latest-supported-v14-redistributable-version)，重启 Python 进程或 IDE 后重试。
2. 如果在 Conda 中仍报错，在已激活的环境中检查 `$env:CONDA_PREFIX\Library\bin\msvcp140.dll`（PowerShell 路径）。Conda 的旧 DLL 可能优先于系统版本加载。用 Conda 包管理器更新当前环境的 VC++ 运行库，或新建环境并重新安装 SDK。通过包管理器更新可保留运行库文件间的版本一致性。

## 许可证

本目录的下载脚本和示例采用 [MIT 许可证](../LICENSE)。脚本下载的 `bcvts_gel2` wheel 适用指尖 SDK 的发布条款。
