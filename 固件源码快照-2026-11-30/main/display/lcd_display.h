#ifndef LCD_DISPLAY_H
#define LCD_DISPLAY_H

#include "gif/lvgl_gif.h"
#include "lvgl_display.h"

#include <esp_lcd_panel_io.h>
#include <esp_lcd_panel_ops.h>
#include <atomic>
#include <memory>

#define PREVIEW_IMAGE_DURATION_MS 5000

class LcdDisplay : public LvglDisplay {
protected:
    esp_lcd_panel_io_handle_t panel_io_ = nullptr;
    esp_lcd_panel_handle_t panel_ = nullptr;

    lv_draw_buf_t draw_buf_;
    lv_obj_t* top_bar_ = nullptr;
    lv_obj_t* status_bar_ = nullptr;
    lv_obj_t* content_ = nullptr;
    lv_obj_t* container_ = nullptr;
    lv_obj_t* side_bar_ = nullptr;
    lv_obj_t* bottom_bar_ = nullptr;
    lv_obj_t* preview_image_ = nullptr;
    lv_obj_t* emoji_label_ = nullptr;
    lv_obj_t* emoji_image_ = nullptr;
    std::unique_ptr<LvglGif> gif_controller_ = nullptr;
    lv_obj_t* emoji_box_ = nullptr;
    lv_obj_t* chat_message_label_ = nullptr;

    /* ===== 大肥鱼极简几何脸（纯代码绘制，不用任何图片）===== */
    lv_obj_t* face_ball_ = nullptr;     // 大黄脸圆（最底层）
    lv_obj_t* face_eye_l_ = nullptr;
    lv_obj_t* face_eye_r_ = nullptr;
    lv_obj_t* face_arc_l_ = nullptr;    // 笑眼月牙（顶部弧线）
    lv_obj_t* face_arc_r_ = nullptr;
    lv_obj_t* face_dot_l_ = nullptr;    // 眼睛高光点
    lv_obj_t* face_dot_r_ = nullptr;
    lv_obj_t* face_mouth_ = nullptr;    // 粗黑弧线嘴
    lv_obj_t* face_mouth_o_ = nullptr;  // O 型嘴（与弧线互斥）
    lv_timer_t* face_blink_timer_ = nullptr;
    lv_obj_t* face_time_label_ = nullptr;   // 顶部时间浮字
    lv_timer_t* face_time_timer_ = nullptr;
    int face_eye_w_ = 0;
    int face_eye_h_ = 0;
    void BuildFace();
    void ApplyFace(const char* emotion);
    void SetFaceEyeShape(int mode);   // 0 睁眼 / 1 开心∩ / 2 待机闭眼︶
    void FaceBlinkOnce();
    void FaceBlinkNow();
    static void FaceBlinkTimerCb(lv_timer_t* t);
    static void FaceDoubleBlinkCb(lv_timer_t* t);
    void ShowTimeBriefly();
    // 赛博头饰（额头状态指示器）
    lv_obj_t* hud_dot_[3] = {nullptr, nullptr, nullptr};
    lv_obj_t* hud_bar_[3] = {nullptr, nullptr, nullptr};
    lv_timer_t* hud_timer_ = nullptr;
    int hud_mode_ = 0;
    int hud_step_ = 0;
    void BuildHud();
    // 板载呼吸灯镜像（右上角小光点）
    lv_obj_t* led_dot_ = nullptr;      // 状态灯（跟随板载 WS2812）
    lv_obj_t* led_net_ = nullptr;      // 网络灯（WiFi 是否连上）
    lv_obj_t* led_pwr_ = nullptr;      // 电源灯（板子在跑）
    lv_timer_t* led_timer_ = nullptr;
    int led_tick_ = 0;
    bool led_wifi_ok_ = false;         // 缓存的 WiFi 状态（每 2 秒刷新一次）
    void BuildLedMirror();
    static void LedMirrorTimerCb(lv_timer_t* t);
    void SetHudMode(int mode);
    static void HudTimerCb(lv_timer_t* t);
    void UpdateSubtitleStyle();   // 字幕样式统一入口
    static void FaceTimeTimerCb(lv_timer_t* t);
    static void FaceTimeFadeOutCb(lv_timer_t* t);

    esp_timer_handle_t preview_timer_ = nullptr;
    std::unique_ptr<LvglImage> preview_image_cached_ = nullptr;
    bool hide_subtitle_ = false;  // Control whether to hide chat messages/subtitles

    void InitializeLcdThemes();
    virtual bool Lock(int timeout_ms = 0) override;
    virtual void Unlock() override;

protected:
    // Add protected constructor
    LcdDisplay(esp_lcd_panel_io_handle_t panel_io, esp_lcd_panel_handle_t panel, int width,
               int height);

public:
    ~LcdDisplay();
    virtual bool SetEmotion(const char* emotion) override;
    virtual void SetStatus(const char* status) override;   // 状态 → 头饰 + 底部小字
    virtual void SetChatMessage(const char* role, const char* content) override;
    virtual void RemoveChatMessage(const char* role, const char* content) override;
    virtual void ClearChatMessages() override;
    virtual void SetPreviewImage(std::unique_ptr<LvglImage> image) override;
    virtual void SetupUI() override;
    // Add theme switching function
    virtual void SetTheme(Theme* theme) override;

    // Set whether to hide chat messages/subtitles
    virtual void SetHideSubtitle(bool hide) override;
};

// SPI LCD display
class SpiLcdDisplay : public LcdDisplay {
public:
    SpiLcdDisplay(esp_lcd_panel_io_handle_t panel_io, esp_lcd_panel_handle_t panel, int width,
                  int height, int offset_x, int offset_y, bool mirror_x, bool mirror_y,
                  bool swap_xy);
};

// RGB LCD display
class RgbLcdDisplay : public LcdDisplay {
public:
    RgbLcdDisplay(esp_lcd_panel_io_handle_t panel_io, esp_lcd_panel_handle_t panel, int width,
                  int height, int offset_x, int offset_y, bool mirror_x, bool mirror_y,
                  bool swap_xy);
};

// MIPI LCD display
class MipiLcdDisplay : public LcdDisplay {
public:
    MipiLcdDisplay(esp_lcd_panel_io_handle_t panel_io, esp_lcd_panel_handle_t panel, int width,
                   int height, int offset_x, int offset_y, bool mirror_x, bool mirror_y,
                   bool swap_xy);
};

#endif  // LCD_DISPLAY_H
