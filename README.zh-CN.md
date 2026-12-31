# BrainCo Revo3 SDK 示例

[English](README.md) | [简体中文](README.zh-CN.md)

本分支配套 Revo3 SDK 2.4.0 预览版。请先获取对应平台的安装包，再按语言完成安装。

[Python 快速开始](#python) · [C++ 快速开始](#c) · [功能与示例](https://app.brainco.cn/docs/revo3-dev/features/) · [API 参考](https://app.brainco.cn/docs/revo3-dev/api-reference/)

## 按任务选示例

| 任务 | 示例或指南 |
| --- | --- |
| 连接灵巧手，读取关节状态和健康信息 | [Python](python/revo3/quickstart.py) · [C++](c/demo/quickstart.cpp) |
| 订阅状态、触觉和健康信息 | [Python](python/revo3/subscriptions.py) · [C++](c/demo/subscriptions.cpp) |
| 读取主链路触觉数据 | [Python](python/revo3/touch_read.py) · [C++](c/demo/touch_read.cpp) |
| 采集独立视触觉指尖数据 | [指尖 SDK 指南](https://github.com/BrainCoTech/brainco-revo3-sdk/blob/dev/python/revo3_fingertip/README.zh.md) |
| 离线预览动作或控制灵巧手 | [动作演示指南](python/revo3/MOTION_DEMOS.zh-CN.md) · [单次控制](#单次控制) |
| 示教、校验记录并回放 | [Python](python/revo3/teach_replay.py) · [C++](c/demo/teach_replay.cpp) |
| 使用图形界面或模拟设备 | [GUI 使用说明](python/gui/README.zh.md) |
| 诊断通信和记录数据 | [Python](python/revo3/device_diagnostics.py) · [C++](c/demo/device_diagnostics.cpp) |
| 构建 SOEM EtherCAT 工具 | [独立 C++ 示例](c/ethercat/README.md) |
| 使用 Linux IgH EtherCAT | [独立 C++ 示例](c/platform/linux/revo3_ec/README.md) |

[Python 示例列表](python/revo3/README.md) · [C++ 示例指南](c/README.zh-CN.md) · [通信协议](https://www.brainco-hz.com/docs/revolimb-hand/revo3/protocol.html)

## 快速开始

### C++

将配套的 C/C++ 预览包解压到仓库根目录，确认 `dist/include` 和 `dist/shared` 均已存在。使用 C++17 编译器和 Make 构建。

`background_streams` 默认读取关节和健康信息，`--touch` 增加主链路触觉。只有 `--run` 会提交一次当前姿态，可能改变手部支撑。请先确认工作空间、控制模式和停止措施。

```bash
make -C c
./c/build/demo/quickstart
./c/build/demo/discover_devices --scan-all
./c/build/demo/subscriptions --count 3
./c/build/demo/subscriptions --stream --count 3
./c/build/demo/background_streams --help
./c/build/demo/multi_hand
./c/build/demo/device_operations --help
./c/build/demo/firmware_update --help
./c/build/demo/touch_read
./c/build/demo/streaming_control --help
```

Linux 用户可选择带运行库的安装包，或使用系统已安装的 libusb 和 libudev。

纯 C++ IgH EtherCAT 示例不使用下载的 SDK 库，因此需要单独构建。运行前请按照 [EtherCAT 指南](c/platform/linux/revo3_ec/README.md) 检查 IgH 主站、`/dev/EtherCAT0` 和所选网卡：

```bash
make -C c/platform/linux/revo3_ec
./c/platform/linux/revo3_ec/revo3_pdo 0
./c/platform/linux/revo3_ec/revo3_benchmark \
  --scenario motor --read full-state --duration 10
```

### Python

#### 1. 安装 SDK

首先创建并激活独立的 Python 环境：

```bash
python3 -m venv .venv
source .venv/bin/activate
```

在 Windows PowerShell 中，使用 `py -3.10 -m venv .venv` 创建环境，然后运行 `.venv\Scripts\Activate.ps1` 激活环境。

请将下面的路径替换为配套预览版 wheel 的实际路径，同时安装示例依赖。

```bash
python -m pip install "/path/to/preview-wheel.whl" ./python
python -c "from bc_revo3_sdk import main_mod as sdk; print(sdk.get_sdk_version())"
```

#### 2. 运行示例

```bash
# 连接 Revo3 灵巧手后运行
python python/revo3/quickstart.py
python python/revo3/discover_devices.py --help
python python/revo3/subscriptions.py --help
python python/revo3/background_streams.py --help
python python/revo3/touch_read.py
python python/revo3/device_operations.py --help
python python/revo3/firmware_update.py --help
python python/revo3/mit_control.py --help

# 启动 GUI 模拟模式
python -m pip install './python[gui]'
python python/gui/main.py --mock
```

在 21 轴灵巧手上，Python `mit_control.py` 和 C++ `mit_control.cpp` 示例使用相同的默认五次 MIT 阻抗计划：频率为 100 Hz，目标位置为各关节配置位置范围的 50%，每个向外和返回分段用时 800 ms，`Kp=3.0`、`Kd=0.3`，前馈电流为零。初始位置容差默认 0.1 度；容差内的越界反馈会在运动前钳制到最近的配置限位。可复用的 C++ 采样器位于 `c/common/revo3_mit_plan.hpp`。

设备速度限位不可读时，MIT 计划和编排动作示例需要 `--speed-limit-rpm RPM`。请根据当前手型和负载指定应用侧速度上限。

## 动作演示

安装 SDK 并构建示例后，在仓库根目录运行以下命令。Python 和 C++ 动作演示默认只做离线预览，只有传入 `--run` 才会连接硬件：

```bash
python python/revo3/gesture_dance_demo.py
./c/build/demo/gesture_dance_demo
```

动作顺序、候选姿态标定、硬件检查、中断行为以及 Python/C++ 差异见[动作演示指南](python/revo3/MOTION_DEMOS.zh-CN.md)（[English](python/revo3/MOTION_DEMOS.md)）。

## 单次控制

`discrete_control` 演示整手单次位置、电流及 MIT 下发，无需 `open_servo()`，
没有心跳或自动重发。需要已供电的 13、16 或 21 自由度 Revo3、SDK 支持的通信链路及
Linux、macOS 或 Windows 环境。

默认只读取当前姿态。添加 `--run` 后，位置模式下发当前姿态，电流模式下发
零电流，MIT 模式下发当前姿态、kp=1、kd=0.1、零速度及零前馈电流。
这些命令可能改变电机行为或灵巧手的支撑状态。执行前，请移除手指运动范围内的障碍物，并确保灵巧手没有抓持或支撑物体。
数组按逻辑关节顺序排列，单位为度、rpm、mA；MIT 第五项是前馈电流（mA）。
目标保持由固件决定，关闭连接不会自动停止控制，应按安全 API 设计停止流程。
发生错误后先检查状态再决定是否重试，命令可能已经生效。

```bash
python python/revo3/discrete_control.py --mode mit --help
```

固件升级示例已显示传输进度。100% 表示传输完成；需重新连接并读取固件版本
确认安装成功。

2.1.2 新增 `--scope joint|finger|thumb`，选择器与 `move_*` 一致：关节从 0 到当前关节数减 1、手指 1=食指到 4=小指、拇指单独使用 thumb。局部下发只写所选关节；手指/拇指逐关节写入，非原子更新，失败后先检查状态。下面命令为只读；添加 `--run` 才下发。

```bash
python python/revo3/discrete_control.py --scope joint --joint-index 0 --mode position
python python/revo3/discrete_control.py --scope finger --finger-index 1 --mode mit
./c/build/demo/discrete_control --scope thumb --mode current
```

## 设置从站 ID（SDK 2.1.2）

Python/C++ `device_operations` 新增 `--new-slave-id`，默认只读，添加 `--run` 才写入。
实际写入后需关闭旧 Manager 并新建 Manager；示例包含重新连接和身份核验。
命令与物理隔离要求见[从站 ID 示例](python/revo3/README.md#set-the-slave-id-sdk-212)。
