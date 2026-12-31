# Revo3 C++ 示例

[English](README.md) | [简体中文](README.zh-CN.md)

C++ 示例要求兼容 C++17 或更新版本的编译器，并使用 `dist/include/revo3/revo3.hpp` 中的 RAII 封装。示例仅适用于 Revo3，覆盖 Modbus 和 CANFD 发现、设备操作、运动、状态及触觉数据。

`platform/linux/revo3_ec` 下的独立 Linux EtherCAT 示例直接使用 IgH `libethercat`，不依赖 Revo3 SDK 主共享库。完整的 EtherCAT 部署和故障排查说明见[英文专项文档](platform/linux/revo3_ec/README.md)。

## 构建

从仓库根目录运行：

```bash
# 先将配套 C/C++ SDK 包解压到仓库根目录。
make -C c
```

纯 C、嵌入式 C 和跨语言绑定使用 `dist/include/revo3-sdk.h`。C++ 应用可包含 `revo3/revo3.hpp`，使用仅可移动的 `revo3::Manager`、`revo3::Hand` 和 `revo3::OperationHandle` API。C++ 对象方法省略冗余的 `revo3_` 前缀；只有 C ABI 符号保留该前缀。

SDK 日志默认同时写入终端和 `logs/` 下带时间戳的文件。请在创建 `revo3::Manager` 前初始化一次日志：

```cpp
revo3::init_logging(LOG_LEVEL_INFO, true);   // Terminal and log file
revo3::init_logging(LOG_LEVEL_DEBUG, false); // Terminal only
```

第一次调用确定进程的输出方式。后续调用可以调整日志级别，但不能替换 logger 输出目标。

最小 C++ 示例：

```cpp
#include <revo3/revo3.hpp>

#include <cstdio>

int main() {
  try {
    revo3::Manager manager;
    auto hand = manager.connect_auto();
    const auto device_info = hand.device_info();
    const auto state = hand.state().snapshot();
    const auto health = hand.health().snapshot();
    std::printf("Connected to %s with %zu motor values; safety=%u\n",
                device_info.serial_number.c_str(), state.motors.positions_deg.size(),
                static_cast<unsigned>(health.safety_state));
    return 0;
  } catch (const revo3::SdkError &error) {
    std::fprintf(stderr, "Revo3 error: %s\n", error.what());
    return 1;
  }
}
```

需要缩小运动范围时，使用 `move_joint()`、`flex_finger()` 或 `move_thumb()`。`quickstart` 参数分别演示这些方式，并避免启动相互重叠的运动。`move_to()` 会立即返回 handle，因此核心 C++ 运动路径不需要协程。

Linux 上单独构建并运行纯 C++ EtherCAT 示例：

```bash
make -C c/platform/linux/revo3_ec
./c/platform/linux/revo3_ec/revo3_benchmark \
  --scenario motor --read full-state --duration 10
```

运行前按照专项文档检查 IgH 主站、`/dev/EtherCAT0` 和所选网卡。

## 运行

设备发现和常用示例：

```bash
./c/build/demo/quickstart
./c/build/demo/list_ports
./c/build/demo/discover_devices --scan-all
./c/build/demo/subscriptions --count 3
./c/build/demo/subscriptions --stream --count 3
./c/build/demo/background_streams --help
./c/build/demo/device_diagnostics --port /dev/ttyUSB0 inspect
./c/build/demo/read_benchmark --protocol rs485 --port /dev/ttyUSB0 --samples 500
./c/build/demo/multi_hand
./c/build/demo/device_operations
./c/build/demo/firmware_update --help
./c/build/demo/touch_read
./c/build/demo/touch_config
./c/build/demo/streaming_control --help
./c/build/demo/mit_control --help
./c/build/demo/teach_replay --help
```

使用 `quickstart --move-joint --joint-index INDEX --angle DEG` 指定逻辑轴和目标角度。
`multi_hand --port NAME` 将发现范围限定在设备共用的端口。设备没有 Touch 能力时，
订阅示例仍会读取 Health。

单关节或整手示教用 `teach_replay record FILE --run`，可选 `--joint 1`。先用 `validate FILE` 离线校验，再用 `replay FILE --run` 回放。

`touch_read` 只读。UF2 和 UF3 可在同一帧中读取指尖力、力矩和阵列数据。UV1～UV4 仅返回已识别的指腹和手掌阵列数据。UV 系列的独立指尖视触觉数据由专用 SDK 读取。

自动识别不可用时，按实际产品代号和已核实的触觉点数配置。例如 UV1：

```bash
./c/build/demo/touch_read --port /dev/ttyUSB0 \
  --layout UV1 --point-counts 57,52,52,52,52,36
```

`--layout` 支持 UF1～UF3、UT1～UT2 和 UV1～UV4。UF2、UF3 和 UV1～UV4 按拇指到小指的指腹、手掌顺序提供 6 个点数；UT1、UT2 按拇指到小指的指尖、指腹交替排列，最后为手掌，共 11 个点数。每个阵列点数必须为正，且不能超过对应产品和部位的容量（UT1、UF2/UF3、UV1/UV2 的手掌上限为 71；UT2、UV3/UV4 的指腹上限为 120，手掌上限为 200）。UF1 无需提供点数；UF3 指尖固定为 48 点，由 SDK 配置。配置仅对当前连接生效，不写入设备，不包含 UV 系列独立视触觉指尖。

`firmware_update` 是独立的破坏性维护流程。它支持 `main`、`image` 和 `motor` 目标，默认超时为 600 秒，且没有 `--run` 时拒绝连接。结果为 `Indeterminate` 时不要立即重试；先检查 operation effect 和 recovery requirement，再验证设备状态。

`mit_control` 与 Python `mit_control.py` 使用相同默认计划：100 Hz 五次轨迹，从初始反馈位置移动到各目标关节配置范围的 50% 后返回，每段 800 ms，`Kp=3.0`、`Kd=0.3`，前馈电流为零。初始位置容差默认 0.1 度，可显式设置为非负值；容差内的越界反馈会先钳制到最近的配置限位。位置或速度限位无效时，示例会在打开 ServoSession 前停止。

`touch_config` 默认只读，显示启用掩码和设备支持的模式。UT1、UF2、UF3、UV1 和 UV2 可使用 `--test-modes` 验证读取模式并尝试恢复原模式。仅在传感器无负载时使用 `--test-tare` 清零。

`list_ports` 列出候选串口，不探测设备。将示例中的 VID/PID 换成适配器的实际值。名单仅对当前进程生效。

`discover_devices` 默认找到第一个匹配项后停止。使用 `--scan-all` 扫描所有候选项，或用 `--port`、`--protocol`、`--slave-id`、`--modbus-baudrate`、`--canfd-data-baudrate` 限制扫描范围。ZQWL 默认依次尝试 `5M`、`4M`、`2M`、`1M`。BrainCo USB2CANFD 默认尝试 `5M`，其他档位需要显式指定且适配器固件须支持所选档位。SocketCAN 在 Linux 配置接口后再扫描。

`background_streams` 默认读取关节和健康信息，`--touch` 增加主链路触觉。先确认工作空间、控制模式和停止措施。使用 `--run` 会发送一次当前姿态并等待通信结果，可能改变手部支撑。

`subscriptions --stream` 使用后台采集并打印实际速率和错过的周期数。省略 `--stream` 时，`subscriptions` 执行有限次数的 State、可选 Touch 和 Health pull subscription，显式关闭各 subscription，并打印运行时计数器。请求周期是 SDK pull 的最小间隔，不代表设备采样率。

需要在发现完成前接收 callback 或取消的底层 C 集成，应直接使用异步 C ABI。传给 callback 的 `CRevo3DetectedDevice` 指针仅在 callback 执行期间有效，返回前复制需要的字段。非零 `slave_id`、`modbus_baudrate` 或 `canfd_data_baudrate` 只探测指定值；零值使用默认列表。GUI 或事件循环应用应保留扫描 handle，并在用户选择设备或取消后依次调用 `revo3_auto_detect_stop()`、`revo3_auto_detect_join()` 和 `revo3_auto_detect_free_handle()`。

## 串口故障排查和清理

如果 `connect_auto` 或设备扫描返回 `Failed to open ... at 5000000 bps: Invalid argument` 或 `No Revo3 device detected`，请检查是否有后台进程仍占用物理串口：

```bash
# 查找占用串口的进程
lsof /dev/tty.usbserial*

# 请求进程正常退出
kill <PID>

# Force termination only if it does not exit
kill -9 <PID>
```

应用退出时始终调用 `hand.close()` 和 `manager.close()`，并正确处理 `SIGINT`（Ctrl+C），确保释放底层操作系统文件描述符。

## 动作演示

四个 C++17 入口分别演示对掌、手指功能、手势舞和经典正弦 servo。默认仅离线预览，只有传入 `--run` 才会连接设备。C++ 可执行文件不调用 Python。

共享动作顺序、安全边界和 Python/C++ 差异见[动作演示指南](../python/revo3/MOTION_DEMOS.zh-CN.md)（[English](../python/revo3/MOTION_DEMOS.md)）。

```bash
./c/build/demo/opposition_demo
./c/build/demo/finger_gesture_demo
./c/build/demo/finger_gesture_demo --dof 16 --gesture victory
./c/build/demo/gesture_dance_demo
./c/build/demo/servo_sine_demo

# Replace the endpoint and address with the intended device
./c/build/demo/gesture_dance_demo --port brainco:0 --slave-id 127 --side right --run
```

候选姿态与 Python 默认值一致，包括 60/60/45 度波浪幅度、连续重叠手指脉冲和对掌时延迟屈指。它们不是经过标定的指尖接触坐标。上述候选姿态适用于 21 关节布局。对掌、手指功能和手势舞按识别到的 13、16 或 21 轴布局选择动作，经典正弦示例要求 21 轴。左手机械间隙仍需单独验证。

通用参数包括 `--tempo`、`--repeat`、`--feedback-tolerance-deg`（默认 0.1 度，保留原有的 0 到 2 度可配置范围）和 `--skip-joints`（逗号分隔的逻辑索引，例如 `2,12,20`）。反馈容差不放宽发送目标的关节限位。排除的关节接收零 Kp、Kd、速度和前馈电流，不主动保持位置。仅容忍显式排除关节的堵转故障；新故障会停止序列。运行前需单独处理软件急停和零力模式，示例不会清故障或自动恢复。

四个示例均使用主机 MIT streaming。每个目标都经过设备限位检查，过渡时间会延长以满足速度限位。示例在步骤之间和约每 250 ms 检查 Health。请求发送间隔为 10 ms，命令超时为 500 ms，但不保证实时。正常结束时返回有界的初始姿态，并对未排除关节检查 5 度返回误差。异常或中断会关闭会话并尝试软件急停，不自动执行返回动作。

经典 servo 默认范围为 0 到 60 度、频率 0.75 Hz、3 个周期，并使用 25 rad/s 临界阻尼滤波。它支持 `--minimum`、`--maximum`、`--frequency`、`--cycles` 和 `--omega`；零值关闭滤波。默认控制四指的 12 个屈伸关节，固定使用 Kp=1、Kd=0.1。与 Python 版本不同，C++ 版本不支持自定义关节、发送率、JSON profile 或结束时卸力。`--tempo` 只缩放过渡时间，不改变正弦频率。

独立对掌示例的食指目标为拇指 `[73,45,40,10,15]` 度、食指屈伸 `[75,65,50]` 度；其余手指使用拇指 `[70,40,35,10,15]` 度和目标手指屈伸 `[70,60,45]` 度。这些未标定候选值不保证指尖接触。

内置姿态是未标定的空载示例值。左右手需分别校准，并逐步检查全关节运动间隙；示例不保证指尖接触、实物抓握或断线后的持续保持。首次运行使用低速、小幅目标，并准备独立停止手段。

## 单次控制

`discrete_control` 演示整手单次位置、电流及 MIT 下发，无需 `open_servo()`，
没有心跳或自动重发。整手和单轴范围使用已连接设备的 13、16 或 21 轴布局。
13 轴布局的食指使用 3 个目标值，其余三指各 2 个。16 和 21 轴布局每指分别使用 3 和 4 个目标值。拇指位置、电流和 MIT 在 13、16、21 轴布局上分别使用 J9–J12、J12–J15 和 J16–J20。

`streaming_control` 和 `mit_control` 按检测到的关节数构造命令。13/16 轴的 MIT 规划
默认选 J1，可用 `--joint INDEX` 指定逻辑轴，用 `--range-fraction` 选择该轴限位范围
内的目标。设备未提供速度限位时，使用 `--speed-limit-rpm` 指定应用侧上限。

默认只读取当前姿态。添加 `--run` 后，位置模式下发当前姿态，电流模式下发
零电流，MIT 模式下发当前姿态、kp=1、kd=0.1、零速度及零前馈电流。
这些命令可能改变电机行为或灵巧手的支撑状态。执行前，请移除手指运动范围内的障碍物，并确保灵巧手没有抓持或支撑物体。
数组按逻辑关节顺序排列，单位为度、rpm、mA；MIT 第五项是前馈电流（mA）。
目标保持由固件决定，关闭连接不会自动停止控制，应按安全 API 设计停止流程。
发生错误后先检查状态再决定是否重试，命令可能已经生效。

```bash
./c/build/demo/discrete_control --mode mit --help
```

固件升级示例已显示传输进度。100% 表示传输完成；需重新连接并读取固件版本
确认安装成功。

`device_operations` 示例也会刷新并打印电机 SN 和版本；触觉读取失败后保留已读取的电机缓存，并报告刷新错误。

2.1.2 新增 `--scope joint|finger|thumb`，选择器与 `move_*` 一致：关节从 0 到当前关节数减 1、手指 1=食指到 4=小指、拇指单独使用 thumb。局部下发只写所选关节；手指/拇指逐关节写入，非原子更新，失败后先检查状态。下面命令为只读；添加 `--run` 才下发。

```bash
python python/revo3/discrete_control.py --scope joint --joint-index 0 --mode position
python python/revo3/discrete_control.py --scope finger --finger-index 1 --mode mit
./c/build/demo/discrete_control --scope thumb --mode current
```

## 设置保护电流

`device_operations` 默认只读，按关节打印保护电流。13、16、21 DOF 均接受 101～600 mA 的整数，默认 500 mA。以下写入示例使用已连接的设备，整手和单关节写法任选其一。写入后请通过配置快照核对各关节的 `joint_protect_current_ma`，不要只看写入应答。拇指差动电机联动设置，需同时核对最后两个关节。

```cpp
hand.config().set_all_joint_protect_current(500);
// Or set J0 only:
// hand.config().set_joint_protect_current(0, 500);
```

```c
int rc = revo3_device_set_all_joint_protect_current(device, 500.0f);
// Or set J0 only:
// int rc = revo3_device_set_joint_protect_current(device, 0, 500.0f);
```

## 设置从站 ID（SDK 2.1.2）

`device_operations` 新增 `--new-slave-id`。默认只读；添加 `--run` 才写入。
地址范围为 1–247，调用前在物理总线上隔离目标手，停止运动和 Servo，
不要与标定或重启同时执行。实际写入会使原 Hand 和传输会话失效，
只关闭 Hand 不够；示例会关闭旧 Manager，新建 Manager，按新地址连接，
并核对从站 ID，可用时核对原设备 SN。响应丢失时不自动重试或假定新地址已生效。

从仓库根目录执行，替换实际串口：

```bash
python python/revo3/device_operations.py --port /dev/ttyUSB0 --new-slave-id 2
./c/build/demo/device_operations /dev/ttyUSB0 --new-slave-id 2
```

上面命令只读；确认目标手已隔离后再添加 `--run`。
