# BrainCo Revo3 SDK Python 示例

[English](README.md) | [简体中文](README.zh-CN.md)

所有示例均使用 `Manager -> Hand` 对象 API。

## 安装

请使用 Python 3.10 或更高版本，以及 Revo3 SDK 2.4.0 及以上的 2.x 版本。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install "/path/to/preview-wheel.whl" ./python
```

在 Windows PowerShell 中，使用 `py -3.10 -m venv .venv` 创建环境，然后运行 `.venv\Scripts\Activate.ps1` 激活环境。

将示例中的路径替换为配套 SDK wheel 的实际路径。以下命令均在仓库根目录运行。

## 命令行

```bash
python python/revo3/quickstart.py
python python/revo3/touch_read.py
python python/revo3/streaming_control.py --help
python python/revo3/background_streams.py --help
python python/revo3/subscriptions.py --stream --count 3
```

示例默认读取关节和健康信息，`--touch` 增加主链路触觉。先确认工作空间、控制模式和停止措施。使用 `--run` 会发送一次当前姿态并等待通信结果，可能改变手部支撑。

使用 `--run --submit` 连续提交当前姿态。示例按 100 Hz 提交 1 秒，将发送上限设为 50 Hz。后台持续采集反馈，新的目标可以覆盖待发目标。

停止提交后，示例最多等待 1 秒，直到 `completed + replaced == submitted`，再打印提交和反馈统计。发送失败、会话提前结束或等待超时会报错。

Servo 示例会连续发送位置指令，保持初始姿态。确认手指活动范围内无障碍物且具备独立的停止手段后，再将 `--help` 换成 `--run`。

完整示例列表见 `python/revo3/README.md`。

对掌、手指功能、手势舞和经典 servo 示例见[动作演示指南](revo3/MOTION_DEMOS.zh-CN.md)（[English](revo3/MOTION_DEMOS.md)）。这些示例默认只做离线预览，只有传入 `--run` 才会连接硬件。

## GUI

PySide GUI 使用相同的 Manager/Hand API，不依赖旧版 `DeviceContext` 层。

```bash
python -m pip install './python[gui]'
python python/gui/main.py
```

独立的视触觉数据通道及其平台专用运行时不属于本 SDK 示例包。

## 单次控制

`discrete_control` 演示整手单次位置、电流及 MIT 下发，无需 `open_servo()`，
没有心跳或自动重发。整手和单轴范围使用已连接设备的 13、16 或 21 轴布局。
13 轴布局的食指使用 3 个目标值，其余三指各 2 个。16 和 21 轴布局每指分别使用 3 和 4 个目标值。拇指依次使用 J9–J12、J12–J15 和 J16–J20。

默认只读取当前姿态。添加 `--run` 后，位置模式下发当前姿态，电流模式下发
零电流，MIT 模式下发当前姿态、kp=1、kd=0.1、零速度及零前馈电流。
这些命令可能改变电机行为或灵巧手的支撑状态。执行前，请移除手指运动范围内的障碍物，并确保灵巧手没有抓持或支撑物体。
数组按逻辑关节顺序排列，单位为度、rpm、mA；MIT 第五项是前馈电流（mA）。
目标保持由固件决定，关闭连接不会自动停止控制，应按安全 API 设计停止流程。
发生错误后先检查状态再决定是否重试，命令可能已经生效。

`streaming_control.py`、`mit_control.py` 和 `trajectory_control.py` 使用实际连接轴数。
13/16 轴的 MIT 规划默认选 J1，可用 `--joint INDEX` 指定其他逻辑轴。设备未提供关节
速度限位时，使用 `--speed-limit-rpm` 指定应用侧上限。
13/16 轴轨迹示例按回读限位小幅运动 J1，再恢复起始姿态。

```bash
python python/revo3/discrete_control.py --mode mit --help
```

固件升级示例已显示传输进度。100% 表示传输完成；需重新连接并读取固件版本
确认安装成功。

`device_operations` 示例也会刷新并打印电机 SN 和版本；触觉读取失败后保留已读取的电机缓存，并报告刷新错误。

## 设置保护电流

`device_operations` 默认只读，按关节打印保护电流。13、16、21 DOF 均接受 101～600 mA 的整数，默认 500 mA。以下写入示例使用已连接的设备，整手和单关节写法任选其一。写入后请通过配置快照核对各关节的 `joint_protect_current_ma`，不要只看写入应答。拇指差动电机联动设置，需同时核对最后两个关节。

```python
await hand.config.set_all_joint_protect_current(500)
# Or set J0 only:
# await hand.config.set_joint_protect_current(0, 500)
```

## 设置从站 ID（SDK 2.1.2）

Python/C++ `device_operations` 新增 `--new-slave-id`，默认只读，添加 `--run` 才写入。
实际写入后需关闭旧 Manager 并新建 Manager；示例包含重新连接和身份核验。
命令与物理隔离要求见[从站 ID 示例](revo3/README.md#set-the-slave-id-sdk-212)。
