# Revo 3 指尖视触觉 SDK 2.3.2

适用于配套交付此指尖模组的 Revo 3 UV2、UV4、UV5。对应的左右手版本代号为 UVL2／UVR2、UVL4／UVR4、UVL5／UVR5。请以设备交付清单确认实际安装的指尖模组。

本 SDK 用于独立指尖视触觉通道的采集、标定和图像解算。整手机构控制与主链路数据请使用 Revo 3 整机 SDK。

## 下载并安装

从仓库根目录进入 `python/revo3_fingertip`，在该目录执行以下命令。用准备安装 SDK 的 **64 位 CPython** 运行下载脚本。脚本会根据系统、架构和 Python 版本选择 wheel，并核对 SHA-256。Linux 要求 glibc 2.31 或更新版本。

| 系统 | CPU 架构 | Python 版本 |
| --- | --- | --- |
| Windows | x64 | 3.9、3.10、3.12 |
| Linux | x64 | 3.9、3.10、3.12 |
| Linux | arm64 | 3.10 |

Linux 可用 Shell 入口。它使用当前环境的 Python，也可用 `PYTHON` 指定目标解释器。

```sh
sh download_revo3_uv2_uv4_uv5_fingertip_sdk.sh
```

Windows PowerShell 可直接运行 Python 脚本。例如，Windows x64、Python 3.10：

```text
python download_revo3_uv2_uv4_uv5_fingertip_sdk.py
python -m pip install ./wheels/bcvts_gel2-2.3.2-cp310-cp310-win_amd64.whl
```

运行可视化示例时，安装同一个 wheel 的 `viz` 扩展：

```text
python -m pip install "./wheels/bcvts_gel2-2.3.2-cp310-cp310-win_amd64.whl[viz]"
```

下载后按脚本打印的文件名替换命令中的 wheel 路径。`--list` 列出所有包，`--wheel 文件名` 为另一台机器下载指定包，`--all` 下载全部 7 个包。

## 运行示例

连接独立指尖传感器，确保当前用户有摄像头访问权限。有多个传感器时，使用 `--serial 序列号` 选择目标设备。开始标定前让指尖接触面保持无载荷。

| 示例 | 作用 | 依赖 |
| --- | --- | --- |
| `example_local_basic.py` | 显示校正图像并打印帧率，按 Esc 或小写 q 退出 | 基础 wheel |
| `example_local.py` | 显示实时图像、深度、标记位移和可用的力数据 | `viz` |
| `example_solver_basic.py` | 从连接的设备导出临时配置，无载荷标定后轻触指尖，按 Enter 采集并将差分图保存为当前目录的 `diff.png` | 基础 wheel |
| `example_solver.py` | 将采集的图像送入独立 Solver，实时显示解算结果 | `viz` |

```text
python examples/example_local_basic.py
python examples/example_local_basic.py --serial YOUR_SENSOR_SERIAL
```

基础采集示例打印的 FPS 是取图和界面刷新的循环帧率。力和力矩输出取决于设备配置和对应的标定数据。完整示例在这类输出缺失时仍显示图像。Solver 示例从当前设备导出配置，使用同一个设备的无载荷参考帧进行标定。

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
- Windows 出现 DLL 初始化错误时，检查应用所在环境是否使用较新的 Microsoft Visual C++ x64 运行库。Conda 环境中的运行库可能优先于系统版本。
- Linux 无法打开窗口时，检查桌面环境与 OpenCV 所需的系统运行库。界面示例需要可用的图形会话。

## 许可证

本目录的下载脚本和示例采用 [MIT 许可证](LICENSE)。脚本下载的 `bcvts_gel2` wheel 适用指尖 SDK 的发布条款。
