# BrainCo Revo3 SDK 示例

[English](README.md) | [简体中文](README.zh-CN.md)

本分支配套 Revo3 SDK 2.3.5。请按语言选择安装步骤和示例。

[Python 快速开始](#python) · [C++ 快速开始](#c) · [开发指南](https://app.brainco.cn/docs/revo3/guide/) · [API 参考](https://app.brainco.cn/docs/revo3/api-reference/)

## 按任务选示例

| 任务 | 示例或指南 |
| --- | --- |
| 连接灵巧手，读取关节状态和健康信息 | [Python](python/revo3/quickstart.py) · [C++](c/demo/quickstart.cpp) |
| 订阅状态、触觉和健康信息 | [Python](python/revo3/subscriptions.py) · [C++](c/demo/subscriptions.cpp) |
| 读取主链路触觉数据 | [Python](python/revo3/touch_sensor.py) · [C++](c/demo/touch_sensor.cpp) |
| 采集独立视触觉指尖数据 | [指尖 SDK 指南（Windows、Linux）](python/revo3_fingertip/README.zh.md) |
| 离线预览动作或控制灵巧手 | [动作演示指南](python/revo3/MOTION_DEMOS.zh-CN.md) · [单次控制](#单次控制) |
| 示教和回放 | [Python](python/revo3/teaching_mode.py) · [C++](c/demo/teaching_mode.cpp) |
| 使用图形界面或模拟设备 | [GUI 使用说明](python/gui/README.zh.md) |
| 诊断通信和记录数据 | [Python](python/revo3/manager_cli.py) |
| 使用 Linux IgH EtherCAT | [独立 C++ 示例](c/platform/linux/revo3_ec/README.md) |

[Python 示例列表](python/revo3/README.md) · [C++ 示例指南](c/README.zh-CN.md) · [通信协议](https://www.brainco-hz.com/docs/revolimb-hand/revo3/protocol.html)

## 快速开始

### C++

```bash
bash download-lib.sh
make -C c
./c/build/demo/quickstart
./c/build/demo/discover_devices --scan-all
./c/build/demo/subscriptions --count 3
./c/build/demo/multi_hand
./c/build/demo/device_operations --help
./c/build/demo/firmware_update --help
./c/build/demo/touch_sensor
```

Linux 默认下载包含运行依赖的 portable 包，不会安装或覆盖系统库。若已安装兼容的 `libusb-1.0-0` 和 `libudev1`，可改用 `bash download-lib.sh --system-deps`，仅下载使用系统依赖的 SDK 包；脚本会检查依赖是否能解析，缺失时保留已有安装。Python wheel 不使用此开关。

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

从 Ali OSS 安装与本仓库版本匹配的 wheel：

```bash
bash python/install_whl.sh 2.3.5
```

#### 2. 运行示例

```bash
python -m pip install ./python

# 连接灵巧手后读取状态
python python/revo3/quickstart.py
python python/revo3/discover_devices.py --help
python python/revo3/subscriptions.py --help
python python/revo3/touch_sensor.py
python python/revo3/device_operations.py --help
python python/revo3/firmware_update.py --help
python python/revo3/mit_plan.py --help

# 启动 GUI 模拟模式
python -m pip install './python[gui]'
python python/gui/main.py --mock
```

Python `mit_plan.py` 和 C++ `mit_plan.cpp` 示例使用相同的默认五次 MIT 阻抗计划：频率为 100 Hz，目标位置为各关节配置位置范围的 50%，每个向外和返回分段用时 800 ms，`Kp=3.0`、`Kd=0.3`，前馈电流为零。初始位置容差默认 0.1 度；容差内的越界反馈会在运动前钳制到最近的配置限位。可复用的 C++ 采样器位于 `c/common/revo3_mit_plan.hpp`。

## 动作演示

安装 SDK 并构建示例后，在仓库根目录运行以下命令。默认只做离线预览，添加 `--run` 后才会连接设备并执行动作。

```bash
python python/revo3/gesture_dance_demo.py
./c/build/demo/gesture_dance_demo
```

[动作演示指南](python/revo3/MOTION_DEMOS.zh-CN.md)

## 单次控制

`discrete_control` 演示整手单次位置、电流及 MIT 下发，无需 `open_servo()`，
没有心跳或自动重发。需要已供电的 21 自由度 Revo3、SDK 支持的通信链路及
Linux、macOS 或 Windows 环境。

默认只读取当前姿态。添加 `--run` 后，位置模式下发当前姿态，电流模式下发
零电流，MIT 模式下发当前姿态、kp=1、kd=0.1、零速度及零前馈电流。
这些命令也可能改变支撑状态或电机行为，执行前应清空工作空间。
数组按逻辑关节顺序排列，单位为度、rpm、mA；MIT 第五项是前馈电流（mA）。
目标保持由固件决定，关闭连接不会自动停止控制，应按安全 API 设计停止流程。
发生错误后先检查状态再决定是否重试，命令可能已经生效。

```bash
python python/revo3/discrete_control.py --mode mit --help
```

固件升级示例已显示传输进度。100% 表示传输完成；需重新连接并读取固件版本
确认安装成功。

2.1.2 新增 `--scope joint|finger|thumb`，选择器与 `move_*` 一致：关节 0–20、手指 1=食指到 4=小指、拇指单独使用 thumb。局部下发只写所选关节；手指/拇指逐关节写入，非原子更新，失败后先检查状态。下面命令为只读；添加 `--run` 才下发。

```bash
python python/revo3/discrete_control.py --scope joint --joint-index 0 --mode position
python python/revo3/discrete_control.py --scope finger --finger-index 1 --mode mit
./c/build/demo/discrete_control --scope thumb --mode current
```

## 设置从站 ID（SDK 2.1.2）

Python/C++ `device_operations` 新增 `--new-slave-id`，默认只读，添加 `--run` 才写入。
实际写入后需关闭旧 Manager 并新建 Manager；示例包含重新连接和身份核验。
命令与物理隔离要求见[从站 ID 示例](python/revo3/README.md#set-the-slave-id-sdk-212)。
