#ifndef _BOARD_CONFIG_H_
#define _BOARD_CONFIG_H_

#include <driver/gpio.h>

/* ===== 音频（和原来一样，不动） ===== */
#define AUDIO_INPUT_SAMPLE_RATE  16000
#define AUDIO_OUTPUT_SAMPLE_RATE 24000

// 如果使用 Duplex I2S 模式，请注释下面一行
#define AUDIO_I2S_METHOD_SIMPLEX

#ifdef AUDIO_I2S_METHOD_SIMPLEX
#define AUDIO_I2S_MIC_GPIO_WS   GPIO_NUM_4
#define AUDIO_I2S_MIC_GPIO_SCK  GPIO_NUM_5
#define AUDIO_I2S_MIC_GPIO_DIN  GPIO_NUM_6
#define AUDIO_I2S_SPK_GPIO_DOUT GPIO_NUM_7
#define AUDIO_I2S_SPK_GPIO_BCLK GPIO_NUM_15
#define AUDIO_I2S_SPK_GPIO_LRCK GPIO_NUM_16
#else
#define AUDIO_I2S_GPIO_WS GPIO_NUM_4
#define AUDIO_I2S_GPIO_BCLK GPIO_NUM_5
#define AUDIO_I2S_GPIO_DIN  GPIO_NUM_6
#define AUDIO_I2S_GPIO_DOUT GPIO_NUM_7
#endif

/* ===== 按键 ===== */
#define BUILTIN_LED_GPIO        GPIO_NUM_48
#define BOOT_BUTTON_GPIO        GPIO_NUM_0
#define TOUCH_BUTTON_GPIO       GPIO_NUM_47   // 按住说话 / 松手结束
#define VOLUME_UP_BUTTON_GPIO   GPIO_NUM_40
#define VOLUME_DOWN_BUTTON_GPIO GPIO_NUM_39

/* ===== 屏幕：ST7789 1.54" 240x240 SPI =====
 * 接线：GND GND / VCC 3V3 / SCL 21 / SDA 9 / RES 12 / DC 11 / CS 10 / BLK 3V3
 * 背光直接接 3V3，常亮，不占引脚（也避开 GPIO3 这个 strapping 脚）
 */
#define DISPLAY_BACKLIGHT_PIN GPIO_NUM_NC
#define DISPLAY_MOSI_PIN      GPIO_NUM_9
#define DISPLAY_CLK_PIN       GPIO_NUM_21
#define DISPLAY_CS_PIN        GPIO_NUM_10
#define DISPLAY_DC_PIN        GPIO_NUM_11
#define DISPLAY_RST_PIN       GPIO_NUM_12

#ifdef CONFIG_LCD_ST7789_240X240
#define LCD_TYPE_ST7789_SERIAL
#define DISPLAY_WIDTH   240
#define DISPLAY_HEIGHT  240
#define DISPLAY_MIRROR_X false
#define DISPLAY_MIRROR_Y false
#define DISPLAY_SWAP_XY false
#define DISPLAY_INVERT_COLOR true
#define DISPLAY_RGB_ORDER  LCD_RGB_ELEMENT_ORDER_RGB
#define DISPLAY_OFFSET_X  0
#define DISPLAY_OFFSET_Y  0
#define DISPLAY_BACKLIGHT_OUTPUT_INVERT false
#define DISPLAY_SPI_MODE 0
#else
#error "LCD Type 必须选 ST7789 240*240（menuconfig -> LCD Type）"
#endif

/* ===== 电机（TB6612 IN1/IN2） ===== */
#define MOTOR_L_IN1 GPIO_NUM_18
#define MOTOR_L_IN2 GPIO_NUM_17
#define MOTOR_R_IN1 GPIO_NUM_14
#define MOTOR_R_IN2 GPIO_NUM_13

/* ===== 灯（原来占 18，已让给电机） ===== */
#define LAMP_GPIO GPIO_NUM_8

#endif // _BOARD_CONFIG_H_
