.DEFAULT_GOAL := all

CXX ?= c++
CXXFLAGS ?= -std=c++17 -Wall -Wextra -O2

ROOT_DIR := ..
INCLUDE_DIR := $(ROOT_DIR)/dist/include
CPP_INCLUDE_DIR := $(INCLUDE_DIR)
BUILD_DIR := build

UNAME_S := $(shell uname -s)
ifeq ($(UNAME_S),Darwin)
  LIB_DIR := $(ROOT_DIR)/dist/shared/mac
  SDK_LIB := $(LIB_DIR)/libbc_revo3_sdk.dylib
  RPATH := -Wl,-rpath,$(abspath $(LIB_DIR))
else ifeq ($(UNAME_S),Linux)
  LIB_DIR := $(ROOT_DIR)/dist/shared/linux
  SDK_LIB := $(LIB_DIR)/libbc_revo3_sdk.so
  RPATH := -Wl,-rpath,$(abspath $(LIB_DIR))
else
  LIB_DIR := $(ROOT_DIR)/dist/shared/win
  SDK_LIB := $(LIB_DIR)/bc_revo3_sdk.dll
  RPATH :=
endif

INCLUDES := -I$(CPP_INCLUDE_DIR) -I$(INCLUDE_DIR)
LDFLAGS := -L$(LIB_DIR) -lbc_revo3_sdk $(RPATH)

TARGETS := $(BUILD_DIR)/demo/background_streams $(BUILD_DIR)/demo/hand_control_mode $(BUILD_DIR)/demo/mit_control $(BUILD_DIR)/demo/teach_replay $(BUILD_DIR)/demo/touch_read $(BUILD_DIR)/demo/read_benchmark $(BUILD_DIR)/demo/device_diagnostics $(BUILD_DIR)/demo/servo_sine_demo $(BUILD_DIR)/demo/finger_gesture_demo $(BUILD_DIR)/demo/recovery $(BUILD_DIR)/demo/servo_drag $(BUILD_DIR)/demo/opposition_demo $(BUILD_DIR)/demo/finger_function_demo $(BUILD_DIR)/demo/gesture_dance_demo $(BUILD_DIR)/demo/servo_classic_demo $(BUILD_DIR)/demo/quickstart $(BUILD_DIR)/demo/list_ports $(BUILD_DIR)/demo/discover_devices $(BUILD_DIR)/demo/subscriptions $(BUILD_DIR)/demo/multi_hand $(BUILD_DIR)/demo/device_operations $(BUILD_DIR)/demo/firmware_update $(BUILD_DIR)/demo/discrete_control $(BUILD_DIR)/demo/touch_sensor $(BUILD_DIR)/demo/touch_config $(BUILD_DIR)/demo/touch_hybrid $(BUILD_DIR)/demo/streaming_control $(BUILD_DIR)/demo/mit_plan $(BUILD_DIR)/demo/teaching_mode $(BUILD_DIR)/demo/control_benchmark $(BUILD_DIR)/demo/feedback_latency $(BUILD_DIR)/demo/trajectory_control $(BUILD_DIR)/demo/manager_cli $(BUILD_DIR)/demo/units $(BUILD_DIR)/demo/rs485_baudrate $(BUILD_DIR)/demo/control_mode $(BUILD_DIR)/demo/concurrent_control $(BUILD_DIR)/demo/finger_motion

LEGACY_TARGETS := demo/auto_detect demo/hand_demo demo/hand_dfu demo/hand_trajectory demo/revo3_feedback_benchmark demo/revo3_manager_mit_plan demo/revo3_manager_multi_hand demo/revo3_manager_operations demo/revo3_manager_quickstart demo/revo3_manager_teaching demo/revo3_manager_touch demo/revo3_mit_plan demo/revo3_monitor demo/revo3_motor demo/revo3_ota_resource demo/revo3_servo demo/revo3_touch

all: $(TARGETS)

$(BUILD_DIR)/demo/quickstart: demo/quickstart.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/list_ports: demo/list_ports.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/discover_devices: demo/discover_devices.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/background_streams: demo/background_streams.cpp common/servo_example.hpp common/teaching_mode_check.hpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(INCLUDE_DIR)/revo3-sdk.h $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/subscriptions: demo/subscriptions.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/multi_hand: demo/multi_hand.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/device_operations: demo/device_operations.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/firmware_update: demo/firmware_update.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/touch_sensor: demo/touch_sensor.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/touch_config: demo/touch_config.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/touch_hybrid: demo/touch_hybrid.cpp demo/touch_config.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/streaming_control: demo/streaming_control.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/mit_plan: demo/mit_plan.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

ifeq ($(UNAME_S),Linux)
$(BUILD_DIR)/demo/subscriptions $(BUILD_DIR)/demo/concurrent_control: LDFLAGS += -pthread
endif

$(BUILD_DIR)/demo/control_benchmark $(BUILD_DIR)/demo/feedback_latency $(BUILD_DIR)/demo/trajectory_control $(BUILD_DIR)/demo/manager_cli $(BUILD_DIR)/demo/units $(BUILD_DIR)/demo/rs485_baudrate $(BUILD_DIR)/demo/control_mode $(BUILD_DIR)/demo/concurrent_control $(BUILD_DIR)/demo/finger_motion: $(BUILD_DIR)/demo/%: demo/%.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/hand_control_mode $(BUILD_DIR)/demo/mit_control $(BUILD_DIR)/demo/teach_replay $(BUILD_DIR)/demo/touch_read $(BUILD_DIR)/demo/read_benchmark $(BUILD_DIR)/demo/device_diagnostics $(BUILD_DIR)/demo/servo_sine_demo $(BUILD_DIR)/demo/finger_gesture_demo $(BUILD_DIR)/demo/recovery $(BUILD_DIR)/demo/servo_drag: $(BUILD_DIR)/demo/%: demo/%.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/read_benchmark $(BUILD_DIR)/demo/control_benchmark: common/benchmark.hpp
$(BUILD_DIR)/demo/servo_drag $(BUILD_DIR)/demo/recovery $(BUILD_DIR)/demo/streaming_control $(BUILD_DIR)/demo/concurrent_control: common/servo_example.hpp
$(BUILD_DIR)/demo/finger_gesture_demo $(BUILD_DIR)/demo/servo_sine_demo: common/motion_demo.hpp common/motion_profiles.hpp
$(BUILD_DIR)/demo/control_mode: demo/hand_control_mode.cpp
$(BUILD_DIR)/demo/mit_control $(BUILD_DIR)/demo/mit_plan: common/revo3_mit_plan.hpp
$(BUILD_DIR)/demo/mit_plan: demo/mit_control.cpp
$(BUILD_DIR)/demo/touch_sensor: demo/touch_read.cpp
$(BUILD_DIR)/demo/feedback_latency: demo/read_benchmark.cpp common/benchmark.hpp
$(BUILD_DIR)/demo/manager_cli: demo/device_diagnostics.cpp
$(BUILD_DIR)/demo/servo_classic_demo: demo/servo_sine_demo.cpp
$(BUILD_DIR)/demo/finger_function_demo: demo/finger_gesture_demo.cpp

$(BUILD_DIR)/demo/teaching_mode: demo/teaching_mode.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(SDK_LIB):
	@echo "Missing SDK library: $(SDK_LIB)"
	@echo "Run: bash download-lib.sh"
	@exit 1

clean:
	rm -rf $(BUILD_DIR)
	rm -f $(LEGACY_TARGETS)
	rm -rf demo/*.dSYM

help:
	@echo "Paired examples: servo_drag recovery control_benchmark read_benchmark trajectory_control device_diagnostics units rs485_baudrate hand_control_mode concurrent_control finger_motion"
	@echo "Build all C++ Revo3 examples: make -C c"
	@echo "Run Revo3 Quickstart:        ./c/build/demo/quickstart [--port /dev/ttyUSB0] [--move]"
	@echo "Run Device Discovery:        ./c/build/demo/discover_devices [--scan-all]"
	@echo "Run C++ feedback:            ./c/build/demo/background_streams"
	@echo "Run Subscriptions:           ./c/build/demo/subscriptions [--count 3]"
	@echo "Run Multi-Hand:              ./c/build/demo/multi_hand"
	@echo "Run Device Operations:       ./c/build/demo/device_operations [--calibrate|--reboot]"
	@echo "Run Firmware Update:         ./c/build/demo/firmware_update --firmware FILE [--target main|image|motor] --run"
	@echo "Run Touch Sensor:            ./c/build/demo/touch_read [--port /dev/ttyUSB0]"
	@echo "Inspect Touch:               ./c/build/demo/touch_config [--port PORT]"
	@echo "Run Revo3 Streaming:         ./c/build/demo/streaming_control [port] --move"
	@echo "Run MIT Plan:                ./c/build/demo/mit_control [port] --run"
	@echo "Run Teaching Mode:           ./c/build/demo/teach_replay --help"

.PHONY: all clean help

$(BUILD_DIR)/demo/opposition_demo $(BUILD_DIR)/demo/finger_function_demo $(BUILD_DIR)/demo/gesture_dance_demo $(BUILD_DIR)/demo/servo_classic_demo: $(BUILD_DIR)/demo/%: demo/%.cpp common/motion_demo.hpp common/motion_profiles.hpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

$(BUILD_DIR)/demo/discrete_control: demo/discrete_control.cpp $(CPP_INCLUDE_DIR)/revo3/revo3.hpp $(SDK_LIB)
	@mkdir -p $(@D)
	$(CXX) $(CXXFLAGS) $(INCLUDES) $< -o $@ $(LDFLAGS)

TEACHING_CHECK_DEMOS := control_benchmark read_benchmark feedback_latency servo_drag \
    streaming_control concurrent_control finger_gesture_demo servo_sine_demo \
    opposition_demo finger_function_demo gesture_dance_demo servo_classic_demo \
    finger_motion teach_replay teaching_mode
$(addprefix $(BUILD_DIR)/demo/,$(TEACHING_CHECK_DEMOS)) $(BUILD_DIR)/tests/motion_demo_test: common/teaching_mode_check.hpp
