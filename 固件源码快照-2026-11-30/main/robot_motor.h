#ifndef __ROBOT_MOTOR_H__
#define __ROBOT_MOTOR_H__

#include <cmath>
#include <cstdlib>
#include <string>

#include <driver/gpio.h>
#include <driver/mcpwm_prelude.h>
#include <esp_log.h>
#include <esp_timer.h>

#include "mcp_server.h"

class RobotMotor;
// Set by the constructor; the serial bridge uses it to drive the wheels
// without owning the motors itself.
extern RobotMotor* g_robot_motor;

// 引脚在 board 的 config.h 里定义；没定义时就当没接电机
#ifndef MOTOR_L_IN1
#define MOTOR_L_IN1 GPIO_NUM_NC
#define MOTOR_L_IN2 GPIO_NUM_NC
#define MOTOR_R_IN1 GPIO_NUM_NC
#define MOTOR_R_IN2 GPIO_NUM_NC
#endif

/*
 * 双路直流电机（TB6612 / DRV8833 之类的 IN1/IN2 接口）
 *
 * 每个电机两路 GPIO：
 *   IN1 = PWM，IN2 = 0  → 正转
 *   IN1 = 0，IN2 = PWM  → 反转
 *   都是 0               → 停
 *
 * 安全策略：任何一次移动都必须在 1~5 秒内结束，到点强制停。
 * 这样即使服务端掉线或模型乱发指令，机器人也不会一直跑。
 */
class RobotMotor {
private:
    static const char* TAG;

    // MCPWM：ESP32 的电机专用 PWM 外设，和 LEDC 完全独立
    static constexpr uint32_t PWM_RES_HZ = 1000000;      // 计数时钟 1 MHz
    static constexpr uint32_t PWM_PERIOD_TICKS = 50;     // 1MHz / 50 = 20 kHz
    static constexpr int MAX_DUTY = 255;                 // 与 DriveSide 的百分比换算保持一致

    gpio_num_t pins_[4];            // 左IN1 左IN2 右IN1 右IN2
    esp_timer_handle_t stop_timer_ = nullptr;
    bool ready_ = false;

    // group0 驱动左轮两路，group1 驱动右轮两路
    mcpwm_timer_handle_t timer_[2] = {nullptr, nullptr};
    mcpwm_oper_handle_t op_[4] = {nullptr, nullptr, nullptr, nullptr};
    mcpwm_cmpr_handle_t cmp_[4] = {nullptr, nullptr, nullptr, nullptr};
    mcpwm_gen_handle_t gen_[4] = {nullptr, nullptr, nullptr, nullptr};

    // ---------- PWM ----------
    void SetupPwm() {
        if (ready_) return;

        // 四个引脚都没配，直接不初始化，避免无谓报错
        if (pins_[0] == GPIO_NUM_NC && pins_[1] == GPIO_NUM_NC &&
            pins_[2] == GPIO_NUM_NC && pins_[3] == GPIO_NUM_NC) {
            ESP_LOGW(TAG, "没有配置电机引脚，电机工具不生效");
            return;
        }

        // MCPWM：两个 group，各管一个电机的两路 IN 脚
        for (int g = 0; g < 2; g++) {
            mcpwm_timer_config_t tcfg = {};
            tcfg.group_id = g;
            tcfg.clk_src = MCPWM_TIMER_CLK_SRC_DEFAULT;
            tcfg.resolution_hz = PWM_RES_HZ;
            tcfg.period_ticks = PWM_PERIOD_TICKS;
            tcfg.count_mode = MCPWM_TIMER_COUNT_MODE_UP;
            esp_err_t err = mcpwm_new_timer(&tcfg, &timer_[g]);
            if (err != ESP_OK) {
                ESP_LOGE(TAG, "MCPWM 定时器 %d 创建失败: %s", g, esp_err_to_name(err));
                return;
            }
            // 必须先 enable 再 start，否则会报 "timer not in enable state"
            // 注意：这里只创建，不启动。
            // 20kHz PWM 会干扰 I2S 麦克风（GPIO 13/14 紧挨 15/16），
            // 所以待机时保持定时器停止，真正动起来才在 MoveFor 里启动。

            for (int i = g * 2; i < g * 2 + 2; i++) {
                if (pins_[i] == GPIO_NUM_NC) continue;

                mcpwm_operator_config_t ocfg = {};
                ocfg.group_id = g;
                err = mcpwm_new_operator(&ocfg, &op_[i]);
                if (err != ESP_OK) {
                    ESP_LOGE(TAG, "MCPWM 操作器 %d 创建失败: %s", i, esp_err_to_name(err));
                    return;
                }
                mcpwm_operator_connect_timer(op_[i], timer_[g]);

                mcpwm_comparator_config_t ccfg = {};
                ccfg.flags.update_cmp_on_tez = true;
                err = mcpwm_new_comparator(op_[i], &ccfg, &cmp_[i]);
                if (err != ESP_OK) {
                    ESP_LOGE(TAG, "MCPWM 比较器 %d 创建失败: %s", i, esp_err_to_name(err));
                    return;
                }

                mcpwm_generator_config_t gcfg = {};
                gcfg.gen_gpio_num = pins_[i];
                err = mcpwm_new_generator(op_[i], &gcfg, &gen_[i]);
                if (err != ESP_OK) {
                    ESP_LOGE(TAG, "MCPWM 生成器 %d 创建失败: %s", i, esp_err_to_name(err));
                    return;
                }

                // 计数归零时拉低、到达比较值时拉高 → 占空比 = cmp / period
                mcpwm_generator_set_action_on_timer_event(gen_[i],
                    MCPWM_GEN_TIMER_EVENT_ACTION(MCPWM_TIMER_DIRECTION_UP, MCPWM_TIMER_EVENT_EMPTY, MCPWM_GEN_ACTION_LOW));
                mcpwm_generator_set_action_on_compare_event(gen_[i],
                    MCPWM_GEN_COMPARE_EVENT_ACTION(MCPWM_TIMER_DIRECTION_UP, cmp_[i], MCPWM_GEN_ACTION_HIGH));
                mcpwm_comparator_set_compare_value(cmp_[i], 0);
            }
        }

        esp_timer_create_args_t args = {};
        args.callback = &RobotMotor::OnStopTimer;
        args.arg = this;
        args.dispatch_method = ESP_TIMER_TASK;
        args.name = "robot_motor_stop";
        esp_err_t err = esp_timer_create(&args, &stop_timer_);
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "停止定时器创建失败: %s", esp_err_to_name(err));
            stop_timer_ = nullptr;
        }

        ready_ = true;
        ESP_LOGI(TAG, "电机 MCPWM 就绪（20kHz，GPIO %d/%d/%d/%d）",
                 static_cast<int>(pins_[0]), static_cast<int>(pins_[1]),
                 static_cast<int>(pins_[2]), static_cast<int>(pins_[3]));
    }

    void SetDuty(int channel, int duty) {
        if (channel < 0 || channel >= 4) return;
        if (pins_[channel] == GPIO_NUM_NC || cmp_[channel] == nullptr) return;
        uint32_t ticks = (duty <= 0)
            ? 0
            : (static_cast<uint32_t>(duty) * PWM_PERIOD_TICKS) / MAX_DUTY;
        if (ticks > PWM_PERIOD_TICKS) ticks = PWM_PERIOD_TICKS;
        mcpwm_comparator_set_compare_value(cmp_[channel], ticks);
    }

    // speed: -100 ~ +100，负数为反转
    void DriveSide(int side, int speed) {
        if (!ready_) return;
        int ch_a = side * 2;
        int ch_b = side * 2 + 1;
        if (pins_[ch_a] == GPIO_NUM_NC || pins_[ch_b] == GPIO_NUM_NC) return;

        if (speed > 100) speed = 100;
        if (speed < -100) speed = -100;

        int duty = std::abs(speed) * MAX_DUTY / 100;
        if (speed > 0) {
            SetDuty(ch_a, duty);
            SetDuty(ch_b, 0);
        } else if (speed < 0) {
            SetDuty(ch_a, 0);
            SetDuty(ch_b, duty);
        } else {
            SetDuty(ch_a, 0);
            SetDuty(ch_b, 0);
        }
    }

    static void OnStopTimer(void* arg) {
        static_cast<RobotMotor*>(arg)->Stop();
    }

    void MoveFor(int left, int right, int seconds) {
        SetupPwm();
        if (!ready_) return;
        if (seconds < 1) seconds = 1;
        if (seconds > 5) seconds = 5;

        if (left == 0 && right == 0) {
            Stop();
            return;
        }

        // 动起来才启动 PWM（待机不跑，避免干扰麦克风）
        for (int g = 0; g < 2; g++) {
            if (timer_[g] != nullptr) {
                mcpwm_timer_enable(timer_[g]);
                mcpwm_timer_start_stop(timer_[g], MCPWM_TIMER_START_NO_STOP);
            }
        }

        DriveSide(0, left);
        DriveSide(1, right);

        if (stop_timer_ != nullptr) {
            esp_timer_stop(stop_timer_);   // 允许多次调用互相覆盖
            esp_timer_start_once(stop_timer_, static_cast<uint64_t>(seconds) * 1000000ULL);
        }
        ESP_LOGI(TAG, "移动 L=%d R=%d，%d 秒后自动停", left, right, seconds);
    }

    // ---------- 工具 ----------
    void RegisterTools() {
        auto& mcp = McpServer::GetInstance();

        mcp.AddTool(
            "self.motor.move",
            "让机器人移动。direction 取值 forward/backward/left/right/stop；"
            "speed 为速度百分比 0-100；seconds 为持续时间，1-5 秒，到点自动停。",
            PropertyList({
                Property("direction", kPropertyTypeString).SetMaxLength(16),
                Property("speed", kPropertyTypeInteger, 50, 0, 100),
                Property("seconds", kPropertyTypeInteger, 2, 1, 5),
            }),
            [this](const PropertyList& p) -> ToolResult {
                std::string dir = p["direction"].value<std::string>();
                int speed = p["speed"].value<int>();
                int sec = p["seconds"].value<int>();

                int left = 0, right = 0;
                if (dir == "forward") {
                    left = speed; right = speed;
                } else if (dir == "backward") {
                    left = -speed; right = -speed;
                } else if (dir == "left") {
                    // 实测 0 号接的是右轮，左右要互换才能真的往左转
                    left = speed; right = -speed;
                } else if (dir == "right") {
                    left = -speed; right = speed;
                } else if (dir == "stop") {
                    Stop();
                    return true;
                } else {
                    return std::unexpected("未知方向: " + dir);
                }
                MoveFor(left, right, sec);
                return std::string("{\"ok\":true,\"direction\":\"") + dir + "\"}";
            });

        mcp.AddTool(
            "self.motor.stop",
            "立即停止移动。",
            PropertyList(),
            [this](const PropertyList&) -> ToolResult {
                Stop();
                return true;
            });

        ESP_LOGI(TAG, "已注册 self.motor.move / self.motor.stop");
    }

public:
    RobotMotor(gpio_num_t l_in1, gpio_num_t l_in2, gpio_num_t r_in1, gpio_num_t r_in2)
        : pins_{l_in1, l_in2, r_in1, r_in2} {
        g_robot_motor = this;
        SetupPwm();
        RegisterTools();
    }

    void Stop() {
        DriveSide(0, 0);
        DriveSide(1, 0);
        // 停完把 PWM 定时器也关掉，回到无干扰状态
        for (int g = 0; g < 2; g++) {
            if (timer_[g] != nullptr) {
                mcpwm_timer_start_stop(timer_[g], MCPWM_TIMER_STOP_EMPTY);
                mcpwm_timer_disable(timer_[g]);
            }
        }
        if (stop_timer_ != nullptr) {
            esp_timer_stop(stop_timer_);
        }
    }

    // ---- serial bridge API (called from serial_bridge.cc) ----
    // dir: forward / backward / left / right / stop, speed 0-100, seconds 1-5
    void BridgeCommand(const std::string& dir, int speed, int seconds) {
        int left = 0, right = 0;
        if (dir == "forward") {
            left = speed;
            right = speed;
        } else if (dir == "backward" || dir == "back") {
            left = -speed;
            right = -speed;
        } else if (dir == "left") {
            left = speed;
            right = -speed;
        } else if (dir == "right") {
            left = -speed;
            right = speed;
        } else {
            Stop();
            return;
        }
        MoveFor(left, right, seconds);
    }
};

inline const char* RobotMotor::TAG = "RobotMotor";

// Global handle set by the RobotMotor constructor (see serial_bridge.cc).
// inline so that every translation unit including this header shares one copy.
inline RobotMotor* g_robot_motor = nullptr;

#endif  // __ROBOT_MOTOR_H__
