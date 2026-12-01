#include "lcd_display.h"
#include "application.h"
#include "assets/lang_config.h"
#include "gif/lvgl_gif.h"
#include "lvgl_theme.h"
#include "settings.h"
#include <ctime>
#include <esp_random.h>
#include <esp_wifi.h>
#include <initializer_list>
#include <string>

#include <esp_err.h>
#include <esp_heap_caps.h>
#include <esp_log.h>
#include <esp_lvgl_port.h>
#include <esp_psram.h>
#include <material_symbols.h>
#include <noto_emoji.h>
#include <src/misc/cache/lv_cache.h>
#include <algorithm>
#include <cstring>
#include <vector>

#include "board.h"

#define TAG "LcdDisplay"

LV_FONT_DECLARE(BUILTIN_TEXT_FONT);
LV_FONT_DECLARE(BUILTIN_ICON_FONT);
LV_FONT_DECLARE(font_material_symbols_30_4);
LV_FONT_DECLARE(font_noto_emoji_30_4);

void LcdDisplay::InitializeLcdThemes() {
    auto text_font = std::make_shared<LvglBuiltInFont>(&BUILTIN_TEXT_FONT);
    auto icon_font = std::make_shared<LvglBuiltInFont>(&BUILTIN_ICON_FONT);
    auto large_icon_font = std::make_shared<LvglBuiltInFont>(&font_material_symbols_30_4);
    auto emoji_font = std::make_shared<LvglBuiltInFont>(&font_noto_emoji_30_4);

    // light theme
    auto light_theme = new LvglTheme("light");
    light_theme->set_background_color(lv_color_hex(0xFFFFFF));
    light_theme->set_text_color(lv_color_hex(0x000000));
    light_theme->set_chat_background_color(lv_color_hex(0xE0E0E0));
    light_theme->set_user_bubble_color(lv_color_hex(0x00FF00));
    light_theme->set_assistant_bubble_color(lv_color_hex(0xDDDDDD));
    light_theme->set_system_bubble_color(lv_color_hex(0xFFFFFF));
    light_theme->set_system_text_color(lv_color_hex(0x000000));
    light_theme->set_border_color(lv_color_hex(0x000000));
    light_theme->set_low_battery_color(lv_color_hex(0x000000));
    light_theme->set_text_font(text_font);
    light_theme->set_icon_font(icon_font);
    light_theme->set_large_icon_font(large_icon_font);
    light_theme->set_emoji_font(emoji_font);

    // dark theme
    auto dark_theme = new LvglTheme("dark");
    dark_theme->set_background_color(lv_color_hex(0x000000));
    dark_theme->set_text_color(lv_color_hex(0xFFFFFF));
    dark_theme->set_chat_background_color(lv_color_hex(0x1F1F1F));
    dark_theme->set_user_bubble_color(lv_color_hex(0x00FF00));
    dark_theme->set_assistant_bubble_color(lv_color_hex(0x222222));
    dark_theme->set_system_bubble_color(lv_color_hex(0x000000));
    dark_theme->set_system_text_color(lv_color_hex(0xFFFFFF));
    dark_theme->set_border_color(lv_color_hex(0xFFFFFF));
    dark_theme->set_low_battery_color(lv_color_hex(0xFF0000));
    dark_theme->set_text_font(text_font);
    dark_theme->set_icon_font(icon_font);
    dark_theme->set_large_icon_font(large_icon_font);
    dark_theme->set_emoji_font(emoji_font);

    // ===== 大肥鱼自定义主题（2026-11-26）=====
    // ocean：深海蓝，默认候选（鱼在水里）
    auto ocean_theme = new LvglTheme("ocean");
    ocean_theme->set_background_color(lv_color_hex(0x0B1E2D));
    ocean_theme->set_text_color(lv_color_hex(0xE8F6FF));
    ocean_theme->set_chat_background_color(lv_color_hex(0x12324A));
    ocean_theme->set_user_bubble_color(lv_color_hex(0x2E8CBF));
    ocean_theme->set_assistant_bubble_color(lv_color_hex(0x16405C));
    ocean_theme->set_system_bubble_color(lv_color_hex(0x0B1E2D));
    ocean_theme->set_system_text_color(lv_color_hex(0xCFE9F7));
    ocean_theme->set_border_color(lv_color_hex(0x2E8CBF));
    ocean_theme->set_low_battery_color(lv_color_hex(0xFF6B6B));
    ocean_theme->set_text_font(text_font);
    ocean_theme->set_icon_font(icon_font);
    ocean_theme->set_large_icon_font(large_icon_font);
    ocean_theme->set_emoji_font(emoji_font);

    // dusk：暮紫，暖一点的夜间配色
    auto dusk_theme = new LvglTheme("dusk");
    dusk_theme->set_background_color(lv_color_hex(0x1A1424));
    dusk_theme->set_text_color(lv_color_hex(0xF0E6FF));
    dusk_theme->set_chat_background_color(lv_color_hex(0x241A33));
    dusk_theme->set_user_bubble_color(lv_color_hex(0x8E6BFF));
    dusk_theme->set_assistant_bubble_color(lv_color_hex(0x2E2145));
    dusk_theme->set_system_bubble_color(lv_color_hex(0x1A1424));
    dusk_theme->set_system_text_color(lv_color_hex(0xE0D4F5));
    dusk_theme->set_border_color(lv_color_hex(0x8E6BFF));
    dusk_theme->set_low_battery_color(lv_color_hex(0xFF7A9A));
    dusk_theme->set_text_font(text_font);
    dusk_theme->set_icon_font(icon_font);
    dusk_theme->set_large_icon_font(large_icon_font);
    dusk_theme->set_emoji_font(emoji_font);

    // paper：米白纸感浅色，白天看得清
    auto paper_theme = new LvglTheme("paper");
    paper_theme->set_background_color(lv_color_hex(0xF7F3E8));
    paper_theme->set_text_color(lv_color_hex(0x2B2B2B));
    paper_theme->set_chat_background_color(lv_color_hex(0xEDE6D6));
    paper_theme->set_user_bubble_color(lv_color_hex(0xFFD79B));
    paper_theme->set_assistant_bubble_color(lv_color_hex(0xE5DCC8));
    paper_theme->set_system_bubble_color(lv_color_hex(0xF7F3E8));
    paper_theme->set_system_text_color(lv_color_hex(0x2B2B2B));
    paper_theme->set_border_color(lv_color_hex(0xC9BFA6));
    paper_theme->set_low_battery_color(lv_color_hex(0xC0392B));
    paper_theme->set_text_font(text_font);
    paper_theme->set_icon_font(icon_font);
    paper_theme->set_large_icon_font(large_icon_font);
    paper_theme->set_emoji_font(emoji_font);

    auto& theme_manager = LvglThemeManager::GetInstance();
    theme_manager.RegisterTheme("light", light_theme);
    theme_manager.RegisterTheme("dark", dark_theme);
    theme_manager.RegisterTheme("ocean", ocean_theme);
    theme_manager.RegisterTheme("dusk", dusk_theme);
    theme_manager.RegisterTheme("paper", paper_theme);
}

LcdDisplay::LcdDisplay(esp_lcd_panel_io_handle_t panel_io, esp_lcd_panel_handle_t panel, int width,
                       int height)
    : panel_io_(panel_io), panel_(panel) {
    width_ = width;
    height_ = height;

    // Initialize LCD themes
    InitializeLcdThemes();

    // Load theme from settings
    Settings settings("display", false);
    std::string theme_name = "dark";  // 强制深色：防止 NVS 里残留 light 导致白底
    current_theme_ = LvglThemeManager::GetInstance().GetTheme(theme_name);

    // Create a timer to hide the preview image
    esp_timer_create_args_t preview_timer_args = {
        .callback =
            [](void* arg) {
                LcdDisplay* display = static_cast<LcdDisplay*>(arg);
                display->SetPreviewImage(nullptr);
            },
        .arg = this,
        .dispatch_method = ESP_TIMER_TASK,
        .name = "preview_timer",
        .skip_unhandled_events = false,
    };
    esp_timer_create(&preview_timer_args, &preview_timer_);
}

SpiLcdDisplay::SpiLcdDisplay(esp_lcd_panel_io_handle_t panel_io, esp_lcd_panel_handle_t panel,
                             int width, int height, int offset_x, int offset_y, bool mirror_x,
                             bool mirror_y, bool swap_xy)
    : LcdDisplay(panel_io, panel, width, height) {
    // draw white
    std::vector<uint16_t> buffer(width_, 0xFFFF);
    for (int y = 0; y < height_; y++) {
        esp_lcd_panel_draw_bitmap(panel_, 0, y, width_, y + 1, buffer.data());
    }

    // Set the display to on
    ESP_LOGI(TAG, "Turning display on");
    {
        esp_err_t __err = esp_lcd_panel_disp_on_off(panel_, true);
        if (__err == ESP_ERR_NOT_SUPPORTED) {
            ESP_LOGW(TAG, "Panel does not support disp_on_off; assuming ON");
        } else {
            ESP_ERROR_CHECK(__err);
        }
    }

    ESP_LOGI(TAG, "Initialize LVGL library");
    lv_init();

#if CONFIG_SPIRAM
    // lv image cache, currently only PNG is supported
    size_t psram_size_mb = esp_psram_get_size() / 1024 / 1024;
    if (psram_size_mb >= 8) {
#if CONFIG_LV_USE_BUILTIN_MALLOC
        // Base TLSF pool is CONFIG_LV_MEM_SIZE_KILOBYTES in PSRAM; grow it so
        // the 2MB decoded-image cache does not exhaust a 2MB-PSRAM-safe pool.
        // TLSF rejects any single pool larger than LV_MEM_SIZE when
        // LV_MEM_POOL_EXPAND_SIZE is 0 (block_size_max = 1 << ceil(log2(LV_MEM_SIZE))).
        const size_t extra_total = 2560 * 1024;
        const size_t chunk_size = LV_MEM_SIZE;
        size_t added = 0;
        while (added < extra_total) {
            size_t this_chunk = extra_total - added;
            if (this_chunk > chunk_size) {
                this_chunk = chunk_size;
            }
            void* pool = heap_caps_malloc(this_chunk, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
            if (pool == nullptr || lv_mem_add_pool(pool, this_chunk) == nullptr) {
                if (pool != nullptr) {
                    heap_caps_free(pool);
                }
                ESP_LOGE(TAG, "Failed to add %uKB LVGL PSRAM pool (added %uKB)",
                         (unsigned)(this_chunk / 1024), (unsigned)(added / 1024));
                break;
            }
            added += this_chunk;
        }
        if (added == extra_total) {
            ESP_LOGI(TAG, "Added %uKB LVGL pool in PSRAM", (unsigned)(added / 1024));
        }
#endif
        lv_image_cache_resize(2 * 1024 * 1024, true);
        ESP_LOGI(TAG, "Use 2MB of PSRAM for image cache");
    } else if (psram_size_mb >= 2) {
        lv_image_cache_resize(512 * 1024, true);
        ESP_LOGI(TAG, "Use 512KB of PSRAM for image cache");
    }
#endif

    ESP_LOGI(TAG, "Initialize LVGL port");
    lvgl_port_cfg_t port_cfg = ESP_LVGL_PORT_INIT_CONFIG();
    port_cfg.task_priority = 1;
#if CONFIG_SOC_CPU_CORES_NUM > 1
    port_cfg.task_affinity = 1;
#endif
    lvgl_port_init(&port_cfg);

    ESP_LOGI(TAG, "Adding LCD display");
    // SPI LCD still needs an internal DMA bounce buffer for PSRAM sources.
    // A full-frame transfer (~150KB) cannot allocate that bounce buffer, so
    // keep a small DMA strip in internal SRAM and partial refresh.
    const lvgl_port_display_cfg_t display_cfg = {
        .io_handle = panel_io_,
        .panel_handle = panel_,
        .control_handle = nullptr,
        .buffer_size = static_cast<uint32_t>(width_ * 20),
        .double_buffer = false,
        .trans_size = 0,
        .hres = static_cast<uint32_t>(width_),
        .vres = static_cast<uint32_t>(height_),
        .monochrome = false,
        .rotation =
            {
                .swap_xy = swap_xy,
                .mirror_x = mirror_x,
                .mirror_y = mirror_y,
            },
        .color_format = LV_COLOR_FORMAT_RGB565,
        .flags =
            {
                .buff_dma = 1,
                .buff_spiram = 0,
                .sw_rotate = 0,
                .swap_bytes = 1,
                .full_refresh = 0,
                .direct_mode = 0,
            },
    };

    display_ = lvgl_port_add_disp(&display_cfg);
    if (display_ == nullptr) {
        ESP_LOGE(TAG, "Failed to add display");
        return;
    }

    if (offset_x != 0 || offset_y != 0) {
        lv_display_set_offset(display_, offset_x, offset_y);
    }
}

// RGB LCD implementation
RgbLcdDisplay::RgbLcdDisplay(esp_lcd_panel_io_handle_t panel_io, esp_lcd_panel_handle_t panel,
                             int width, int height, int offset_x, int offset_y, bool mirror_x,
                             bool mirror_y, bool swap_xy)
    : LcdDisplay(panel_io, panel, width, height) {
    // draw white
    std::vector<uint16_t> buffer(width_, 0xFFFF);
    for (int y = 0; y < height_; y++) {
        esp_lcd_panel_draw_bitmap(panel_, 0, y, width_, y + 1, buffer.data());
    }

    ESP_LOGI(TAG, "Initialize LVGL library");
    lv_init();

    ESP_LOGI(TAG, "Initialize LVGL port");
    lvgl_port_cfg_t port_cfg = ESP_LVGL_PORT_INIT_CONFIG();
    port_cfg.task_priority = 1;
    port_cfg.timer_period_ms = 50;
    lvgl_port_init(&port_cfg);

    ESP_LOGI(TAG, "Adding LCD display");
    const lvgl_port_display_cfg_t display_cfg = {
        .io_handle = panel_io_,
        .panel_handle = panel_,
        .buffer_size = static_cast<uint32_t>(width_ * 20),
        .double_buffer = true,
        .hres = static_cast<uint32_t>(width_),
        .vres = static_cast<uint32_t>(height_),
        .rotation =
            {
                .swap_xy = swap_xy,
                .mirror_x = mirror_x,
                .mirror_y = mirror_y,
            },
        .flags =
            {
                .buff_dma = 1,
                .swap_bytes = 0,
                .full_refresh = 1,
                .direct_mode = 1,
            },
    };

    const lvgl_port_display_rgb_cfg_t rgb_cfg = {.flags = {
                                                     .bb_mode = true,
                                                     .avoid_tearing = true,
                                                 }};

    display_ = lvgl_port_add_disp_rgb(&display_cfg, &rgb_cfg);
    if (display_ == nullptr) {
        ESP_LOGE(TAG, "Failed to add RGB display");
        return;
    }

    if (offset_x != 0 || offset_y != 0) {
        lv_display_set_offset(display_, offset_x, offset_y);
    }
}

MipiLcdDisplay::MipiLcdDisplay(esp_lcd_panel_io_handle_t panel_io, esp_lcd_panel_handle_t panel,
                               int width, int height, int offset_x, int offset_y, bool mirror_x,
                               bool mirror_y, bool swap_xy)
    : LcdDisplay(panel_io, panel, width, height) {
    ESP_LOGI(TAG, "Initialize LVGL library");
    lv_init();

    ESP_LOGI(TAG, "Initialize LVGL port");
    lvgl_port_cfg_t port_cfg = ESP_LVGL_PORT_INIT_CONFIG();
    lvgl_port_init(&port_cfg);

    ESP_LOGI(TAG, "Adding LCD display");
    const lvgl_port_display_cfg_t disp_cfg = {
        .io_handle = panel_io,
        .panel_handle = panel,
        .control_handle = nullptr,
        .buffer_size = static_cast<uint32_t>(width_ * 50),
        .double_buffer = false,
        .hres = static_cast<uint32_t>(width_),
        .vres = static_cast<uint32_t>(height_),
        .monochrome = false,
        /* Rotation values must be same as used in esp_lcd for initial settings of the screen */
        .rotation =
            {
                .swap_xy = swap_xy,
                .mirror_x = mirror_x,
                .mirror_y = mirror_y,
            },
        .flags =
            {
                .buff_dma = true,
                .buff_spiram = false,
                .sw_rotate = true,
            },
    };

    const lvgl_port_display_dsi_cfg_t dpi_cfg = {.flags = {
                                                     .avoid_tearing = false,
                                                 }};
    display_ = lvgl_port_add_disp_dsi(&disp_cfg, &dpi_cfg);
    if (display_ == nullptr) {
        ESP_LOGE(TAG, "Failed to add display");
        return;
    }

    if (offset_x != 0 || offset_y != 0) {
        lv_display_set_offset(display_, offset_x, offset_y);
    }
}

LcdDisplay::~LcdDisplay() {
    SetPreviewImage(nullptr);

    // Clean up GIF controller
    if (gif_controller_) {
        gif_controller_->Stop();
        gif_controller_.reset();
    }

    if (preview_timer_ != nullptr) {
        esp_timer_stop(preview_timer_);
        esp_timer_delete(preview_timer_);
    }

    if (preview_image_ != nullptr) {
        lv_obj_del(preview_image_);
    }
    if (chat_message_label_ != nullptr) {
        lv_obj_del(chat_message_label_);
    }
    if (emoji_label_ != nullptr) {
        lv_obj_del(emoji_label_);
    }
    if (emoji_image_ != nullptr) {
        lv_obj_del(emoji_image_);
    }
    if (emoji_box_ != nullptr) {
        lv_obj_del(emoji_box_);
    }
    if (content_ != nullptr) {
        lv_obj_del(content_);
    }
    if (bottom_bar_ != nullptr) {
        lv_obj_del(bottom_bar_);
    }
    if (status_bar_ != nullptr) {
        lv_obj_del(status_bar_);
    }
    if (top_bar_ != nullptr) {
        lv_obj_del(top_bar_);
    }
    if (side_bar_ != nullptr) {
        lv_obj_del(side_bar_);
    }
    if (container_ != nullptr) {
        lv_obj_del(container_);
    }
    if (display_ != nullptr) {
        lv_display_delete(display_);
    }

    if (panel_ != nullptr) {
        esp_lcd_panel_del(panel_);
    }
    if (panel_io_ != nullptr) {
        esp_lcd_panel_io_del(panel_io_);
    }
}

bool LcdDisplay::Lock(int timeout_ms) { return lvgl_port_lock(timeout_ms); }

void LcdDisplay::Unlock() { lvgl_port_unlock(); }

#if CONFIG_USE_WECHAT_MESSAGE_STYLE
void LcdDisplay::SetupUI() {
    // Prevent duplicate calls - if already called, return early
    if (setup_ui_called_) {
        ESP_LOGW(TAG, "SetupUI() called multiple times, skipping duplicate call");
        return;
    }

    Display::SetupUI();  // Mark SetupUI as called
    DisplayLockGuard lock(this);

    auto lvgl_theme = static_cast<LvglTheme*>(current_theme_);
    auto text_font = lvgl_theme->text_font()->font();
    auto icon_font = lvgl_theme->icon_font()->font();
    auto large_icon_font = lvgl_theme->large_icon_font()->font();

    auto screen = lv_screen_active();
    lv_obj_set_style_text_font(screen, text_font, 0);
    lv_obj_set_style_text_color(screen, lvgl_theme->text_color(), 0);
    lv_obj_set_style_bg_color(screen, lvgl_theme->background_color(), 0);

    /* Container */
    container_ = lv_obj_create(screen);
    lv_obj_set_size(container_, LV_HOR_RES, LV_VER_RES);
    lv_obj_set_style_radius(container_, 0, 0);
    lv_obj_set_flex_flow(container_, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_all(container_, 0, 0);
    lv_obj_set_style_border_width(container_, 0, 0);
    lv_obj_set_style_pad_row(container_, 0, 0);
    lv_obj_set_style_bg_color(container_, lvgl_theme->background_color(), 0);
    lv_obj_set_style_border_color(container_, lvgl_theme->border_color(), 0);

    /* Layer 1: Top bar - for status icons */
    top_bar_ = lv_obj_create(container_);
    lv_obj_set_size(top_bar_, LV_HOR_RES, LV_SIZE_CONTENT);
    lv_obj_set_style_radius(top_bar_, 0, 0);
    lv_obj_set_style_bg_opa(top_bar_, LV_OPA_TRANSP, 0);  // 50% opacity background
    lv_obj_set_style_bg_color(top_bar_, lvgl_theme->background_color(), 0);
    lv_obj_set_style_border_width(top_bar_, 0, 0);
    lv_obj_set_style_pad_all(top_bar_, 0, 0);
    lv_obj_set_style_pad_top(top_bar_, lvgl_theme->spacing(2), 0);
    lv_obj_set_style_pad_bottom(top_bar_, lvgl_theme->spacing(2), 0);
    lv_obj_set_style_pad_left(top_bar_, lvgl_theme->spacing(4), 0);
    lv_obj_set_style_pad_right(top_bar_, lvgl_theme->spacing(4), 0);
    lv_obj_set_flex_flow(top_bar_, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(top_bar_, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER,
                          LV_FLEX_ALIGN_CENTER);
    lv_obj_set_scrollbar_mode(top_bar_, LV_SCROLLBAR_MODE_OFF);

    // Left icon
    network_label_ = lv_label_create(top_bar_);
    lv_label_set_text(network_label_, "");
    lv_obj_set_style_text_font(network_label_, icon_font, 0);
    lv_obj_set_style_text_color(network_label_, lvgl_theme->text_color(), 0);

    // Right icons container
    lv_obj_t* right_icons = lv_obj_create(top_bar_);
    lv_obj_set_size(right_icons, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
    lv_obj_set_style_bg_opa(right_icons, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(right_icons, 0, 0);
    lv_obj_set_style_pad_all(right_icons, 0, 0);
    lv_obj_set_flex_flow(right_icons, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(right_icons, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_CENTER,
                          LV_FLEX_ALIGN_CENTER);

    mute_label_ = lv_label_create(right_icons);
    lv_label_set_text(mute_label_, "");
    lv_obj_set_style_text_font(mute_label_, icon_font, 0);
    lv_obj_set_style_text_color(mute_label_, lvgl_theme->text_color(), 0);

    battery_label_ = lv_label_create(right_icons);
    lv_label_set_text(battery_label_, "");
    lv_obj_set_style_text_font(battery_label_, icon_font, 0);
    lv_obj_set_style_text_color(battery_label_, lvgl_theme->text_color(), 0);
    lv_obj_set_style_margin_left(battery_label_, lvgl_theme->spacing(2), 0);

    /* Layer 2: Status bar - for center text labels */
    status_bar_ = lv_obj_create(screen);
    lv_obj_set_size(status_bar_, LV_HOR_RES, LV_SIZE_CONTENT);
    lv_obj_set_style_radius(status_bar_, 0, 0);
    lv_obj_set_style_bg_opa(status_bar_, LV_OPA_TRANSP, 0);  // Transparent background
    lv_obj_set_style_border_width(status_bar_, 0, 0);
    lv_obj_set_style_pad_all(status_bar_, 0, 0);
    lv_obj_set_style_pad_top(status_bar_, lvgl_theme->spacing(2), 0);
    lv_obj_set_style_pad_bottom(status_bar_, lvgl_theme->spacing(2), 0);
    lv_obj_set_scrollbar_mode(status_bar_, LV_SCROLLBAR_MODE_OFF);
    lv_obj_set_style_layout(status_bar_, LV_LAYOUT_NONE, 0);  // Use absolute positioning
    lv_obj_align(status_bar_, LV_ALIGN_TOP_MID, 0, 0);        // Overlap with top_bar_

    notification_label_ = lv_label_create(status_bar_);
    lv_obj_set_width(notification_label_, LV_HOR_RES * 0.8);
    lv_obj_set_style_text_align(notification_label_, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_text_color(notification_label_, lvgl_theme->text_color(), 0);
    lv_label_set_text(notification_label_, "");
    lv_obj_align(notification_label_, LV_ALIGN_CENTER, 0, 0);
    lv_obj_add_flag(notification_label_, LV_OBJ_FLAG_HIDDEN);

    status_label_ = lv_label_create(status_bar_);
    lv_obj_set_width(status_label_, LV_HOR_RES * 0.8);
    lv_label_set_long_mode(status_label_, LV_LABEL_LONG_SCROLL_CIRCULAR);
    lv_obj_set_style_text_align(status_label_, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_text_color(status_label_, lvgl_theme->text_color(), 0);
    lv_label_set_text(status_label_, Lang::Strings::INITIALIZING);
    lv_obj_align(status_label_, LV_ALIGN_CENTER, 0, 0);

    /* Content - Chat area */
    content_ = lv_obj_create(container_);
    lv_obj_set_style_radius(content_, 0, 0);
    lv_obj_set_width(content_, LV_HOR_RES);
    lv_obj_set_flex_grow(content_, 1);
    lv_obj_set_style_pad_all(content_, lvgl_theme->spacing(4), 0);
    lv_obj_set_style_border_width(content_, 0, 0);
    lv_obj_set_style_bg_color(content_, lvgl_theme->chat_background_color(),
                              0);  // Background for chat area

    // Enable scrolling for chat content
    lv_obj_set_scrollbar_mode(content_, LV_SCROLLBAR_MODE_OFF);
    lv_obj_set_scroll_dir(content_, LV_DIR_VER);

    // Create a flex container for chat messages
    lv_obj_set_flex_flow(content_, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_flex_align(content_, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START);
    lv_obj_set_style_pad_row(content_, lvgl_theme->spacing(4), 0);  // Space between messages

    // We'll create chat messages dynamically in SetChatMessage
    chat_message_label_ = nullptr;

    low_battery_popup_ = lv_obj_create(screen);
    lv_obj_set_scrollbar_mode(low_battery_popup_, LV_SCROLLBAR_MODE_OFF);
    lv_obj_set_size(low_battery_popup_, LV_HOR_RES * 0.9, text_font->line_height * 2);
    lv_obj_align(low_battery_popup_, LV_ALIGN_BOTTOM_MID, 0, -lvgl_theme->spacing(4));
    lv_obj_set_style_bg_color(low_battery_popup_, lvgl_theme->low_battery_color(), 0);
    lv_obj_set_style_radius(low_battery_popup_, lvgl_theme->spacing(4), 0);
    low_battery_label_ = lv_label_create(low_battery_popup_);
    lv_label_set_text(low_battery_label_, Lang::Strings::BATTERY_NEED_CHARGE);
    lv_obj_set_style_text_color(low_battery_label_, lv_color_white(), 0);
    lv_obj_center(low_battery_label_);
    lv_obj_add_flag(low_battery_popup_, LV_OBJ_FLAG_HIDDEN);

    emoji_image_ = lv_img_create(screen);
    lv_obj_align(emoji_image_, LV_ALIGN_TOP_MID, 0,
                 text_font->line_height + lvgl_theme->spacing(8));

    // Display AI logo while booting
    emoji_label_ = lv_label_create(screen);
    lv_obj_center(emoji_label_);
    lv_obj_set_style_text_font(emoji_label_, large_icon_font, 0);
    lv_obj_set_style_text_color(emoji_label_, lvgl_theme->text_color(), 0);
    lv_label_set_text(emoji_label_, MATERIAL_SYMBOLS_ROBOT_2);
}
#if CONFIG_IDF_TARGET_ESP32P4
#define MAX_MESSAGES 40
#else
#define MAX_MESSAGES 20
#endif
void LcdDisplay::SetChatMessage(const char* role, const char* content) {
    if (!setup_ui_called_) {
        ESP_LOGW(TAG, "SetChatMessage('%s', '%s') called before SetupUI() - message will be lost!",
                 role, content);
    }
    DisplayLockGuard lock(this);
    if (content_ == nullptr) {
        if (setup_ui_called_) {
            ESP_LOGW(TAG,
                     "SetChatMessage('%s', '%s') failed: content_ is nullptr (SetupUI() was called "
                     "but container not created)",
                     role, content);
        }
        return;
    }

    // Check if message count exceeds limit
    uint32_t child_count = lv_obj_get_child_cnt(content_);
    if (child_count >= MAX_MESSAGES) {
        // Delete the oldest message (first child object)
        lv_obj_t* first_child = lv_obj_get_child(content_, 0);
        if (first_child != nullptr) {
            lv_obj_del(first_child);
            // Refresh child count after deletion
            child_count = lv_obj_get_child_cnt(content_);
        }
        // Scroll to the last message immediately (get last_child after deletion)
        if (child_count > 0) {
            lv_obj_t* last_child = lv_obj_get_child(content_, child_count - 1);
            if (last_child != nullptr && lv_obj_is_valid(last_child)) {
                lv_obj_scroll_to_view_recursive(last_child, LV_ANIM_OFF);
            }
        }
    }

    // Collapse system messages (if it's a system message, check if the last message is also a
    // system message)
    if (strcmp(role, "system") == 0) {
        // Refresh child count to get accurate count after potential deletion above
        child_count = lv_obj_get_child_cnt(content_);
        if (child_count > 0) {
            // Get the last message container
            lv_obj_t* last_container = lv_obj_get_child(content_, child_count - 1);
            if (last_container != nullptr && lv_obj_is_valid(last_container) &&
                lv_obj_get_child_cnt(last_container) > 0) {
                // Get the bubble inside the container
                lv_obj_t* last_bubble = lv_obj_get_child(last_container, 0);
                if (last_bubble != nullptr && lv_obj_is_valid(last_bubble)) {
                    // Check if bubble type is system message
                    void* bubble_type_ptr = lv_obj_get_user_data(last_bubble);
                    if (bubble_type_ptr != nullptr &&
                        strcmp((const char*)bubble_type_ptr, "system") == 0) {
                        // If the last message is also a system message, delete it
                        lv_obj_del(last_container);
                    }
                }
            }
        }
    } else {
        // Hide the centered AI logo
        lv_obj_add_flag(emoji_label_, LV_OBJ_FLAG_HIDDEN);
    }

    // Avoid empty message boxes
    if (strlen(content) == 0) {
        return;
    }

    auto lvgl_theme = static_cast<LvglTheme*>(current_theme_);

    // Create a message bubble
    lv_obj_t* msg_bubble = lv_obj_create(content_);
    lv_obj_set_style_radius(msg_bubble, 8, 0);
    lv_obj_set_scrollbar_mode(msg_bubble, LV_SCROLLBAR_MODE_OFF);
    lv_obj_set_style_border_width(msg_bubble, 0, 0);
    lv_obj_set_style_pad_all(msg_bubble, lvgl_theme->spacing(4), 0);

    // Create the message text
    lv_obj_t* msg_text = lv_label_create(msg_bubble);
    lv_label_set_text(msg_text, content);

    // Calculate bubble width constraints
    lv_coord_t max_width = LV_HOR_RES * 85 / 100 - 16;  // 85% of screen width
    lv_coord_t min_width = 20;

    // Let LVGL calculate the natural text width first
    lv_obj_set_width(msg_text, LV_SIZE_CONTENT);
    lv_obj_update_layout(msg_text);
    lv_coord_t text_width = lv_obj_get_width(msg_text);

    // Ensure text width is not less than minimum width
    if (text_width < min_width) {
        text_width = min_width;
    }

    // Constrain to max width
    lv_coord_t bubble_width = (text_width < max_width) ? text_width : max_width;

    // Set message text width
    lv_obj_set_width(msg_text, bubble_width);
    lv_label_set_long_mode(msg_text, LV_LABEL_LONG_WRAP);

    // Set bubble width
    lv_obj_set_width(msg_bubble, bubble_width);
    lv_obj_set_height(msg_bubble, LV_SIZE_CONTENT);

    // Set alignment and style based on message role
    if (strcmp(role, "user") == 0) {
        // User messages are right-aligned with green background
        lv_obj_set_style_bg_color(msg_bubble, lvgl_theme->user_bubble_color(), 0);
        lv_obj_set_style_bg_opa(msg_bubble, LV_OPA_70, 0);
        // Set text color for contrast
        lv_obj_set_style_text_color(msg_text, lvgl_theme->text_color(), 0);

        // Set custom attribute to mark bubble type
        lv_obj_set_user_data(msg_bubble, (void*)"user");

        // Set appropriate width for content
        lv_obj_set_width(msg_bubble, LV_SIZE_CONTENT);
        lv_obj_set_height(msg_bubble, LV_SIZE_CONTENT);

        // Don't grow
        lv_obj_set_style_flex_grow(msg_bubble, 0, 0);
    } else if (strcmp(role, "assistant") == 0) {
        // Assistant messages are left-aligned with white background
        lv_obj_set_style_bg_color(msg_bubble, lvgl_theme->assistant_bubble_color(), 0);
        lv_obj_set_style_bg_opa(msg_bubble, LV_OPA_70, 0);
        // Set text color for contrast
        lv_obj_set_style_text_color(msg_text, lvgl_theme->text_color(), 0);

        // Set custom attribute to mark bubble type
        lv_obj_set_user_data(msg_bubble, (void*)"assistant");

        // Set appropriate width for content
        lv_obj_set_width(msg_bubble, LV_SIZE_CONTENT);
        lv_obj_set_height(msg_bubble, LV_SIZE_CONTENT);

        // Don't grow
        lv_obj_set_style_flex_grow(msg_bubble, 0, 0);
    } else if (strcmp(role, "system") == 0) {
        // System messages are center-aligned with light gray background
        lv_obj_set_style_bg_color(msg_bubble, lvgl_theme->system_bubble_color(), 0);
        lv_obj_set_style_bg_opa(msg_bubble, LV_OPA_70, 0);
        // Set text color for contrast
        lv_obj_set_style_text_color(msg_text, lvgl_theme->system_text_color(), 0);

        // Set custom attribute to mark bubble type
        lv_obj_set_user_data(msg_bubble, (void*)"system");

        // Set appropriate width for content
        lv_obj_set_width(msg_bubble, LV_SIZE_CONTENT);
        lv_obj_set_height(msg_bubble, LV_SIZE_CONTENT);

        // Don't grow
        lv_obj_set_style_flex_grow(msg_bubble, 0, 0);
    }

    // Create a full-width container for user messages to ensure right alignment
    if (strcmp(role, "user") == 0) {
        // Create a full-width container
        lv_obj_t* container = lv_obj_create(content_);
        lv_obj_set_width(container, LV_HOR_RES);
        lv_obj_set_height(container, LV_SIZE_CONTENT);

        // Make container transparent and borderless
        lv_obj_set_style_bg_opa(container, LV_OPA_TRANSP, 0);
        lv_obj_set_style_border_width(container, 0, 0);
        lv_obj_set_style_pad_all(container, 0, 0);

        // Move the message bubble into this container
        lv_obj_set_parent(msg_bubble, container);

        // Right align the bubble in the container
        lv_obj_align(msg_bubble, LV_ALIGN_RIGHT_MID, -25, 0);

        // Auto-scroll to this container
        lv_obj_scroll_to_view_recursive(container, LV_ANIM_ON);
    } else if (strcmp(role, "system") == 0) {
        // Create full-width container for system messages to ensure center alignment
        lv_obj_t* container = lv_obj_create(content_);
        lv_obj_set_width(container, LV_HOR_RES);
        lv_obj_set_height(container, LV_SIZE_CONTENT);

        lv_obj_set_style_bg_opa(container, LV_OPA_TRANSP, 0);
        lv_obj_set_style_border_width(container, 0, 0);
        lv_obj_set_style_pad_all(container, 0, 0);

        lv_obj_set_parent(msg_bubble, container);
        lv_obj_align(msg_bubble, LV_ALIGN_CENTER, 0, 0);
        lv_obj_scroll_to_view_recursive(container, LV_ANIM_ON);
    } else {
        // For assistant messages
        // Left align assistant messages
        lv_obj_align(msg_bubble, LV_ALIGN_LEFT_MID, 0, 0);

        // Auto-scroll to the message bubble
        lv_obj_scroll_to_view_recursive(msg_bubble, LV_ANIM_ON);
    }

    // Store reference to the latest message label
    chat_message_label_ = msg_text;
}

void LcdDisplay::SetPreviewImage(std::unique_ptr<LvglImage> image) {
    DisplayLockGuard lock(this);
    if (content_ == nullptr) {
        return;
    }

    if (image == nullptr) {
        return;
    }

    auto lvgl_theme = static_cast<LvglTheme*>(current_theme_);
    // Create a message bubble for image preview
    lv_obj_t* img_bubble = lv_obj_create(content_);
    lv_obj_set_style_radius(img_bubble, 8, 0);
    lv_obj_set_scrollbar_mode(img_bubble, LV_SCROLLBAR_MODE_OFF);
    lv_obj_set_style_border_width(img_bubble, 0, 0);
    lv_obj_set_style_pad_all(img_bubble, lvgl_theme->spacing(4), 0);

    // Set image bubble background color (similar to system message)
    lv_obj_set_style_bg_color(img_bubble, lvgl_theme->assistant_bubble_color(), 0);
    lv_obj_set_style_bg_opa(img_bubble, LV_OPA_70, 0);

    // Set custom attribute to mark bubble type
    lv_obj_set_user_data(img_bubble, (void*)"image");

    // Create the image object inside the bubble
    lv_obj_t* preview_image = lv_image_create(img_bubble);

    // Calculate appropriate size for the image
    lv_coord_t max_width = LV_HOR_RES * 70 / 100;   // 70% of screen width
    lv_coord_t max_height = LV_VER_RES * 50 / 100;  // 50% of screen height

    // Calculate zoom factor to fit within maximum dimensions
    auto img_dsc = image->image_dsc();
    lv_coord_t img_width = img_dsc->header.w;
    lv_coord_t img_height = img_dsc->header.h;
    if (img_width == 0 || img_height == 0) {
        img_width = max_width;
        img_height = max_height;
        ESP_LOGW(TAG, "Invalid image dimensions: %ld x %ld, using default dimensions: %ld x %ld",
                 img_width, img_height, max_width, max_height);
    }

    lv_coord_t zoom_w = (max_width * 256) / img_width;
    lv_coord_t zoom_h = (max_height * 256) / img_height;
    lv_coord_t zoom = (zoom_w < zoom_h) ? zoom_w : zoom_h;

    // Ensure zoom doesn't exceed 256 (100%)
    if (zoom > 256)
        zoom = 256;

    // Set image properties
    lv_image_set_src(preview_image, img_dsc);
    lv_image_set_scale(preview_image, zoom);

    // Add event handler to clean up LvglImage when image is deleted
    // We need to transfer ownership of the unique_ptr to the event callback
    LvglImage* raw_image = image.release();  // Release ownership of smart pointer
    lv_obj_add_event_cb(
        preview_image,
        [](lv_event_t* e) {
            LvglImage* img = (LvglImage*)lv_event_get_user_data(e);
            if (img != nullptr) {
                delete img;  // Properly release memory by deleting LvglImage object
            }
        },
        LV_EVENT_DELETE, (void*)raw_image);

    // Calculate actual scaled image dimensions
    lv_coord_t scaled_width = (img_width * zoom) / 256;
    lv_coord_t scaled_height = (img_height * zoom) / 256;

    // Set bubble size to be 16 pixels larger than the image (8 pixels on each side)
    lv_obj_set_width(img_bubble, scaled_width + 16);
    lv_obj_set_height(img_bubble, scaled_height + 16);

    // Don't grow in flex layout
    lv_obj_set_style_flex_grow(img_bubble, 0, 0);

    // Center the image within the bubble
    lv_obj_center(preview_image);

    // Left align the image bubble like assistant messages
    lv_obj_align(img_bubble, LV_ALIGN_LEFT_MID, 0, 0);

    // Auto-scroll to the image bubble
    lv_obj_scroll_to_view_recursive(img_bubble, LV_ANIM_ON);
}

void LcdDisplay::RemoveChatMessage(const char* role, const char* content) {
    DisplayLockGuard lock(this);
    if (content_ == nullptr || role == nullptr || content == nullptr) {
        return;
    }
    for (uint32_t i = 0; i < lv_obj_get_child_cnt(content_); ++i) {
        auto container = lv_obj_get_child(content_, i);
        auto bubble = container;
        auto bubble_role = static_cast<const char*>(lv_obj_get_user_data(bubble));
        if (bubble_role == nullptr && lv_obj_get_child_cnt(bubble) > 0) {
            bubble = lv_obj_get_child(bubble, 0);
            bubble_role = static_cast<const char*>(lv_obj_get_user_data(bubble));
        }
        if (bubble_role == nullptr || strcmp(bubble_role, role) != 0 ||
            lv_obj_get_child_cnt(bubble) == 0) {
            continue;
        }
        auto label = lv_obj_get_child(bubble, 0);
        if (strcmp(lv_label_get_text(label), content) != 0) {
            continue;
        }
        if (chat_message_label_ == label) {
            chat_message_label_ = nullptr;
        }
        lv_obj_del(container);
        if (lv_obj_get_child_cnt(content_) == 0 && emoji_label_ != nullptr) {
            lv_obj_remove_flag(emoji_label_, LV_OBJ_FLAG_HIDDEN);
        }
        return;
    }
}

void LcdDisplay::ClearChatMessages() {
    DisplayLockGuard lock(this);
    if (content_ == nullptr) {
        return;
    }

    // Use lv_obj_clean to delete all children of content_ (chat message bubbles)
    lv_obj_clean(content_);

    // Reset chat_message_label_ as it has been deleted
    chat_message_label_ = nullptr;

    // Show the centered AI logo (emoji_label_) again
    if (emoji_label_ != nullptr) {
        lv_obj_remove_flag(emoji_label_, LV_OBJ_FLAG_HIDDEN);
    }

    ESP_LOGI(TAG, "Chat messages cleared");
}
#else
void LcdDisplay::SetupUI() {
    // Prevent duplicate calls - if already called, return early
    if (setup_ui_called_) {
        ESP_LOGW(TAG, "SetupUI() called multiple times, skipping duplicate call");
        return;
    }

    Display::SetupUI();  // Mark SetupUI as called
    DisplayLockGuard lock(this);
    LvglTheme* lvgl_theme = static_cast<LvglTheme*>(current_theme_);
    auto text_font = lvgl_theme->text_font()->font();
    auto icon_font = lvgl_theme->icon_font()->font();
    auto large_icon_font = lvgl_theme->large_icon_font()->font();

    auto screen = lv_screen_active();
    lv_obj_set_style_text_font(screen, text_font, 0);
    lv_obj_set_style_text_color(screen, lvgl_theme->text_color(), 0);
    lv_obj_set_style_bg_color(screen, lvgl_theme->background_color(), 0);

    /* Container - used as background */
    container_ = lv_obj_create(screen);
    lv_obj_set_size(container_, LV_HOR_RES, LV_VER_RES);
    lv_obj_set_style_radius(container_, 0, 0);
    lv_obj_set_style_pad_all(container_, 0, 0);
    lv_obj_set_style_border_width(container_, 0, 0);
    lv_obj_set_style_bg_color(container_, lvgl_theme->background_color(), 0);
    lv_obj_set_style_border_color(container_, lvgl_theme->border_color(), 0);

    /* Bottom layer: emoji_box_ - centered display */
    emoji_box_ = lv_obj_create(screen);
    lv_obj_set_size(emoji_box_, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
    lv_obj_set_style_bg_opa(emoji_box_, LV_OPA_TRANSP, 0);
    lv_obj_set_style_pad_all(emoji_box_, 0, 0);
    lv_obj_set_style_border_width(emoji_box_, 0, 0);
    lv_obj_align(emoji_box_, LV_ALIGN_CENTER, 0, 0);

    emoji_label_ = lv_label_create(emoji_box_);
    lv_obj_set_style_text_font(emoji_label_, large_icon_font, 0);
    lv_obj_set_style_text_color(emoji_label_, lvgl_theme->text_color(), 0);
    lv_label_set_text(emoji_label_, MATERIAL_SYMBOLS_ROBOT_2);

    emoji_image_ = lv_img_create(emoji_box_);
    lv_obj_center(emoji_image_);
    lv_obj_add_flag(emoji_image_, LV_OBJ_FLAG_HIDDEN);

    BuildFace();  // 大肥鱼：纯代码几何脸

    /* Middle layer: preview_image_ - centered display */
    preview_image_ = lv_image_create(screen);
    lv_obj_set_size(preview_image_, width_ / 2, height_ / 2);
    lv_obj_align(preview_image_, LV_ALIGN_CENTER, 0, 0);
    lv_obj_add_flag(preview_image_, LV_OBJ_FLAG_HIDDEN);

    /* Layer 1: Top bar - for status icons */
    top_bar_ = lv_obj_create(screen);
    lv_obj_set_size(top_bar_, LV_HOR_RES, LV_SIZE_CONTENT);
    lv_obj_set_style_radius(top_bar_, 0, 0);
    lv_obj_set_style_bg_opa(top_bar_, LV_OPA_TRANSP, 0);  // 50% opacity background
    lv_obj_set_style_bg_color(top_bar_, lvgl_theme->background_color(), 0);
    lv_obj_set_style_border_width(top_bar_, 0, 0);
    lv_obj_set_style_pad_all(top_bar_, 0, 0);
    lv_obj_set_style_pad_top(top_bar_, lvgl_theme->spacing(2), 0);
    lv_obj_set_style_pad_bottom(top_bar_, lvgl_theme->spacing(2), 0);
    lv_obj_set_style_pad_left(top_bar_, lvgl_theme->spacing(4), 0);
    lv_obj_set_style_pad_right(top_bar_, lvgl_theme->spacing(4), 0);
    lv_obj_set_flex_flow(top_bar_, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(top_bar_, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER,
                          LV_FLEX_ALIGN_CENTER);
    lv_obj_set_scrollbar_mode(top_bar_, LV_SCROLLBAR_MODE_OFF);
    lv_obj_align(top_bar_, LV_ALIGN_TOP_MID, 0, 0);

    // Left icon
    network_label_ = lv_label_create(top_bar_);
    lv_label_set_text(network_label_, "");
    lv_obj_set_style_text_font(network_label_, icon_font, 0);
    lv_obj_set_style_text_color(network_label_, lvgl_theme->text_color(), 0);

    // Right icons container
    lv_obj_t* right_icons = lv_obj_create(top_bar_);
    lv_obj_set_size(right_icons, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
    lv_obj_set_style_bg_opa(right_icons, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(right_icons, 0, 0);
    lv_obj_set_style_pad_all(right_icons, 0, 0);
    lv_obj_set_flex_flow(right_icons, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(right_icons, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_CENTER,
                          LV_FLEX_ALIGN_CENTER);

    mute_label_ = lv_label_create(right_icons);
    lv_label_set_text(mute_label_, "");
    lv_obj_set_style_text_font(mute_label_, icon_font, 0);
    lv_obj_set_style_text_color(mute_label_, lvgl_theme->text_color(), 0);

    battery_label_ = lv_label_create(right_icons);
    lv_label_set_text(battery_label_, "");
    lv_obj_set_style_text_font(battery_label_, icon_font, 0);
    lv_obj_set_style_text_color(battery_label_, lvgl_theme->text_color(), 0);
    lv_obj_set_style_margin_left(battery_label_, lvgl_theme->spacing(2), 0);

    /* Layer 2: Status bar - for center text labels */
    status_bar_ = lv_obj_create(screen);
    lv_obj_set_size(status_bar_, LV_HOR_RES, LV_SIZE_CONTENT);
    lv_obj_set_style_radius(status_bar_, 0, 0);
    lv_obj_set_style_bg_opa(status_bar_, LV_OPA_TRANSP, 0);  // Transparent background
    lv_obj_set_style_border_width(status_bar_, 0, 0);
    lv_obj_set_style_pad_all(status_bar_, 0, 0);
    lv_obj_set_style_pad_top(status_bar_, lvgl_theme->spacing(2), 0);
    lv_obj_set_style_pad_bottom(status_bar_, lvgl_theme->spacing(2), 0);
    lv_obj_set_scrollbar_mode(status_bar_, LV_SCROLLBAR_MODE_OFF);
    lv_obj_set_style_layout(status_bar_, LV_LAYOUT_NONE, 0);  // Use absolute positioning
    lv_obj_align(status_bar_, LV_ALIGN_TOP_MID, 0, 0);        // Overlap with top_bar_

    notification_label_ = lv_label_create(status_bar_);
    lv_obj_set_width(notification_label_, LV_HOR_RES * 0.75);
    lv_obj_set_style_text_align(notification_label_, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_text_color(notification_label_, lvgl_theme->text_color(), 0);
    lv_label_set_text(notification_label_, "");
    lv_obj_align(notification_label_, LV_ALIGN_CENTER, 0, 0);
    lv_obj_add_flag(notification_label_, LV_OBJ_FLAG_HIDDEN);

    status_label_ = lv_label_create(status_bar_);
    lv_obj_set_width(status_label_, LV_HOR_RES * 0.75);
    lv_label_set_long_mode(status_label_, LV_LABEL_LONG_SCROLL_CIRCULAR);
    lv_obj_set_style_text_align(status_label_, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_text_color(status_label_, lvgl_theme->text_color(), 0);
    lv_label_set_text(status_label_, Lang::Strings::INITIALIZING);
    lv_obj_align(status_label_, LV_ALIGN_CENTER, 0, 0);

#if CONFIG_USE_MULTILINE_CHAT_MESSAGE
    /* Bottom bar - auto height, grows upward with wrapped text */
    bottom_bar_ = lv_obj_create(screen);
    lv_obj_set_width(bottom_bar_, LV_HOR_RES);
    lv_obj_set_height(bottom_bar_, LV_SIZE_CONTENT);
    lv_obj_set_style_radius(bottom_bar_, 0, 0);
    lv_obj_set_style_bg_color(bottom_bar_, lvgl_theme->background_color(), 0);
    lv_obj_set_style_bg_opa(bottom_bar_, LV_OPA_TRANSP, 0);
    lv_obj_set_style_text_color(bottom_bar_, lvgl_theme->text_color(), 0);
    lv_obj_set_style_pad_all(bottom_bar_, lvgl_theme->spacing(4), 0);
    lv_obj_set_style_border_width(bottom_bar_, 0, 0);
    lv_obj_set_scrollbar_mode(bottom_bar_, LV_SCROLLBAR_MODE_OFF);
    lv_obj_align(bottom_bar_, LV_ALIGN_BOTTOM_MID, 0, 0);

    /* chat_message_label_ placed in bottom_bar_, multiline wrapped display */
    chat_message_label_ = lv_label_create(bottom_bar_);
    lv_label_set_text(chat_message_label_, "");
    lv_obj_set_width(chat_message_label_, LV_HOR_RES - lvgl_theme->spacing(8));
    lv_label_set_long_mode(chat_message_label_, LV_LABEL_LONG_WRAP);
    lv_obj_set_style_text_align(chat_message_label_, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_text_color(chat_message_label_, lvgl_theme->text_color(), 0);
    lv_obj_align(chat_message_label_, LV_ALIGN_CENTER, 0, 0);
    lv_obj_add_flag(bottom_bar_, LV_OBJ_FLAG_HIDDEN);  // Hide until there is content
#else
    /* Top layer: Bottom bar - fixed height at bottom */
    bottom_bar_ = lv_obj_create(screen);
    lv_obj_set_size(bottom_bar_, LV_HOR_RES, text_font->line_height + lvgl_theme->spacing(8));
    lv_obj_set_style_radius(bottom_bar_, 0, 0);
    lv_obj_set_style_bg_color(bottom_bar_, lvgl_theme->background_color(), 0);
    lv_obj_set_style_bg_opa(bottom_bar_, LV_OPA_TRANSP, 0);  // 大肥鱼：字幕不切黑条，压在暗角上
    lv_obj_set_style_text_color(bottom_bar_, lvgl_theme->text_color(), 0);
    lv_obj_set_style_pad_all(bottom_bar_, 0, 0);
    lv_obj_set_style_pad_left(bottom_bar_, lvgl_theme->spacing(4), 0);
    lv_obj_set_style_pad_right(bottom_bar_, lvgl_theme->spacing(4), 0);
    lv_obj_set_style_border_width(bottom_bar_, 0, 0);
    lv_obj_set_scrollbar_mode(bottom_bar_, LV_SCROLLBAR_MODE_OFF);
    lv_obj_align(bottom_bar_, LV_ALIGN_BOTTOM_MID, 0, 0);

    /* chat_message_label_ placed in bottom_bar_, single-line horizontal scroll */
    chat_message_label_ = lv_label_create(bottom_bar_);
    lv_label_set_text(chat_message_label_, "");
    lv_obj_set_width(chat_message_label_, LV_HOR_RES - lvgl_theme->spacing(8));
    lv_label_set_long_mode(chat_message_label_, LV_LABEL_LONG_SCROLL_CIRCULAR);
    lv_obj_set_style_text_align(chat_message_label_, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_text_color(chat_message_label_, lvgl_theme->text_color(), 0);
    lv_obj_align(chat_message_label_, LV_ALIGN_CENTER, 0, 0);

    // Start scrolling after a delay (short text won't scroll)
    static lv_anim_t a;
    lv_anim_init(&a);
    lv_anim_set_delay(&a, 1000);
    lv_anim_set_repeat_count(&a, LV_ANIM_REPEAT_INFINITE);
    lv_obj_set_style_anim(chat_message_label_, &a, LV_PART_MAIN);
    lv_obj_set_style_anim_duration(chat_message_label_, lv_anim_speed_clamped(60, 300, 60000),
                                   LV_PART_MAIN);
    lv_obj_add_flag(bottom_bar_, LV_OBJ_FLAG_HIDDEN);  // Hide until there is content
#endif

    low_battery_popup_ = lv_obj_create(screen);
    lv_obj_set_scrollbar_mode(low_battery_popup_, LV_SCROLLBAR_MODE_OFF);
    lv_obj_set_size(low_battery_popup_, LV_HOR_RES * 0.9, text_font->line_height * 2);
    lv_obj_align(low_battery_popup_, LV_ALIGN_BOTTOM_MID, 0, -lvgl_theme->spacing(4));
    lv_obj_set_style_bg_color(low_battery_popup_, lvgl_theme->low_battery_color(), 0);
    lv_obj_set_style_radius(low_battery_popup_, lvgl_theme->spacing(4), 0);

    low_battery_label_ = lv_label_create(low_battery_popup_);
    lv_label_set_text(low_battery_label_, Lang::Strings::BATTERY_NEED_CHARGE);
    lv_obj_set_style_text_color(low_battery_label_, lv_color_white(), 0);
    lv_obj_center(low_battery_label_);
    lv_obj_add_flag(low_battery_popup_, LV_OBJ_FLAG_HIDDEN);
        // ===== 一刀切：所有容器/状态条一律无边框、无底色（那圈虚线就是它们带的默认边框）=====
    auto kill_box = [](lv_obj_t* o) {
        if (o == nullptr) return;
        lv_obj_set_style_bg_opa(o, LV_OPA_TRANSP, 0);
        lv_obj_set_style_border_width(o, 0, 0);
        lv_obj_set_style_outline_width(o, 0, 0);
        lv_obj_set_style_shadow_width(o, 0, 0);
        lv_obj_set_style_radius(o, 0, 0);
    };
    kill_box(top_bar_);
    kill_box(status_bar_);
    kill_box(container_);
    kill_box(bottom_bar_);
    kill_box(side_bar_);

    // 顶部文字 / WiFi 图标一律不显示（状态改到额头头饰 + 底部小字）
    if (status_label_ != nullptr) lv_obj_add_flag(status_label_, LV_OBJ_FLAG_HIDDEN);
    if (network_label_ != nullptr) lv_obj_add_flag(network_label_, LV_OBJ_FLAG_HIDDEN);
    if (mute_label_ != nullptr) lv_obj_add_flag(mute_label_, LV_OBJ_FLAG_HIDDEN);
    if (battery_label_ != nullptr) lv_obj_add_flag(battery_label_, LV_OBJ_FLAG_HIDDEN);
    if (top_bar_ != nullptr) lv_obj_add_flag(top_bar_, LV_OBJ_FLAG_HIDDEN);
    if (status_bar_ != nullptr) lv_obj_add_flag(status_bar_, LV_OBJ_FLAG_HIDDEN);

    // 状态小字：复用 notification_label_，压在字幕位置，极小、淡青、无框
    if (notification_label_ != nullptr) {
        lv_obj_set_style_text_color(notification_label_, lv_color_hex(0xD8FFFF), 0);
        lv_obj_set_style_text_opa(notification_label_, LV_OPA_80, 0);
        lv_obj_set_style_shadow_color(notification_label_, lv_color_hex(0x000000), 0);
        lv_obj_set_style_shadow_width(notification_label_, 5, 0);
        lv_obj_set_style_shadow_opa(notification_label_, LV_OPA_70, 0);
        lv_obj_set_width(notification_label_, LV_HOR_RES);
        lv_obj_align(notification_label_, LV_ALIGN_BOTTOM_MID, 0, -2);
    }
UpdateSubtitleStyle();  // 字幕样式统一入口

    // ===== 时间：亮白 + 暗阴影，平时隐藏 =====
    face_time_label_ = lv_label_create(screen);
    lv_label_set_text(face_time_label_, "");
    lv_obj_set_style_text_color(face_time_label_, lv_color_hex(0xFFFFFF), 0);
    lv_obj_set_style_text_font(face_time_label_, text_font, 0);
    lv_obj_set_style_shadow_color(face_time_label_, lv_color_hex(0x000000), 0);
    lv_obj_set_style_shadow_width(face_time_label_, 8, 0);
    lv_obj_set_style_shadow_opa(face_time_label_, LV_OPA_80, 0);
    lv_obj_align(face_time_label_, LV_ALIGN_TOP_MID, 0, 14);
    lv_obj_add_flag(face_time_label_, LV_OBJ_FLAG_HIDDEN);
    face_time_timer_ = lv_timer_create(FaceTimeTimerCb, 45000, this);
}

void LcdDisplay::SetPreviewImage(std::unique_ptr<LvglImage> image) {
    DisplayLockGuard lock(this);
    if (preview_image_ == nullptr) {
        ESP_LOGE(TAG, "Preview image is not initialized");
        return;
    }

    if (image == nullptr) {
        esp_timer_stop(preview_timer_);
        lv_obj_remove_flag(emoji_box_, LV_OBJ_FLAG_HIDDEN);
        lv_obj_add_flag(preview_image_, LV_OBJ_FLAG_HIDDEN);
        preview_image_cached_.reset();
        if (gif_controller_) {
            gif_controller_->Start();
        }
        return;
    }

    preview_image_cached_ = std::move(image);
    auto img_dsc = preview_image_cached_->image_dsc();
    lv_image_set_src(preview_image_, img_dsc);
    if (img_dsc->header.w > 0 && img_dsc->header.h > 0) {
        // zoom factor 0.5
        lv_image_set_scale(preview_image_, 128 * width_ / img_dsc->header.w);
    }

    // Hide emoji_box_
    if (gif_controller_) {
        gif_controller_->Stop();
    }
    lv_obj_add_flag(emoji_box_, LV_OBJ_FLAG_HIDDEN);
    lv_obj_remove_flag(preview_image_, LV_OBJ_FLAG_HIDDEN);
    esp_timer_stop(preview_timer_);
    ESP_ERROR_CHECK(esp_timer_start_once(preview_timer_, PREVIEW_IMAGE_DURATION_MS * 1000));
}

void LcdDisplay::SetChatMessage(const char* role, const char* content) {
    if (!setup_ui_called_) {
        ESP_LOGW(TAG, "SetChatMessage('%s', '%s') called before SetupUI() - message will be lost!",
                 role, content);
    }
    DisplayLockGuard lock(this);
    if (chat_message_label_ == nullptr) {
        if (setup_ui_called_) {
            ESP_LOGW(TAG,
                     "SetChatMessage('%s', '%s') failed: chat_message_label_ is nullptr (SetupUI() "
                     "was called but label not created)",
                     role, content);
        }
        return;
    }
    lv_anim_delete(chat_message_label_, nullptr);
    lv_label_set_text(chat_message_label_, content);
    // Show bottom_bar_ only when there is content (and subtitle is not globally hidden)
    if (bottom_bar_ != nullptr) {
        if (content == nullptr || content[0] == '\0') {
            lv_obj_add_flag(bottom_bar_, LV_OBJ_FLAG_HIDDEN);
        } else if (!hide_subtitle_) {
            lv_obj_remove_flag(bottom_bar_, LV_OBJ_FLAG_HIDDEN);
        }
    }
#if CONFIG_USE_MULTILINE_CHAT_MESSAGE
    // Re-align bottom_bar_ after text change so it stays anchored to the bottom
    // as its height adapts to the wrapped content.
    if (bottom_bar_ != nullptr) {
        lv_obj_align(bottom_bar_, LV_ALIGN_BOTTOM_MID, 0, 0);
    }
#endif
}

void LcdDisplay::RemoveChatMessage(const char* role, const char* content) {
    DisplayLockGuard lock(this);
    if (chat_message_label_ == nullptr || content == nullptr ||
        strcmp(lv_label_get_text(chat_message_label_), content) != 0) {
        return;
    }
    // The classic layout has one text slot and does not distinguish message roles.
    lv_anim_delete(chat_message_label_, nullptr);
    lv_label_set_text(chat_message_label_, "");
    if (bottom_bar_ != nullptr) {
        lv_obj_add_flag(bottom_bar_, LV_OBJ_FLAG_HIDDEN);
    }
}

void LcdDisplay::ClearChatMessages() {
    DisplayLockGuard lock(this);
    // In non-wechat mode, just clear the chat message label and hide the bar
    if (chat_message_label_ != nullptr) {
        lv_label_set_text(chat_message_label_, "");
    }
    if (bottom_bar_ != nullptr) {
        lv_obj_add_flag(bottom_bar_, LV_OBJ_FLAG_HIDDEN);
    }
}
#endif

/* ================= 大肥鱼：拉斯维加斯球体 · 经典黄脸 Emoji =================
 * 图层（Z 轴，从下到上）：
 *   1) 纯黑底
 *   2) 大黄脸圆（85% 屏宽，黄→橙黄垂直渐变 + 暖光晕）
 *   3) 五官：黑椭圆眼 + 白高光 + 嘴（粗弧线 / O 型，两者互斥显示）
 * 动态：随机眨眼(2.5~6s，15% 连眨) + 眼珠无规律微游走 + 情绪控制的嘴型状态机
 * 全部用 lv_anim，无阻塞延时
 */
namespace {
constexpr uint32_t kFaceYellow = 0xFFCC00;
constexpr uint32_t kFaceYellow2 = 0xFF9F00;
constexpr uint32_t kFaceInk = 0x000000;

constexpr int kBaseY = -24;        // 高光点基准 Y（相对眼心）
constexpr int kDotStartX = -16;    // 高光点基准 X（偏左上一点）


void face_anim_height(void* obj, int32_t v) {
    lv_obj_t* eye = static_cast<lv_obj_t*>(obj);
    lv_obj_set_height(eye, v);
    // 高光点是眼睛的子对象：眨眼时跟着藏/露，平时完全不动
    uint32_t n = lv_obj_get_child_count(eye);
    for (uint32_t i = 0; i < n; ++i) {
        lv_obj_t* ch = lv_obj_get_child(eye, i);
        if (v < 30) {
            lv_obj_add_flag(ch, LV_OBJ_FLAG_HIDDEN);
        } else {
            lv_obj_remove_flag(ch, LV_OBJ_FLAG_HIDDEN);
        }
    }
}


lv_obj_t* face_ellipse(lv_obj_t* parent, int w, int h, uint32_t color, bool glow) {
    lv_obj_t* o = lv_obj_create(parent);
    lv_obj_remove_flag(o, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_remove_flag(o, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_size(o, w, h);
    lv_obj_set_style_radius(o, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_color(o, lv_color_hex(color), 0);
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(o, 0, 0);
    lv_obj_set_style_pad_all(o, 0, 0);
    if (glow) {
        lv_obj_set_style_shadow_color(o, lv_color_hex(color), 0);
        lv_obj_set_style_shadow_width(o, 20, 0);
        lv_obj_set_style_shadow_spread(o, 5, 0);
        lv_obj_set_style_shadow_opa(o, LV_OPA_70, 0);
    }
    return o;
}

lv_obj_t* face_arc(lv_obj_t* parent, int w, int h, int from, int to, int width,
                   uint32_t color) {
    lv_obj_t* a = lv_arc_create(parent);
    lv_obj_remove_flag(a, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_remove_flag(a, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_size(a, w, h);
    lv_obj_set_style_pad_all(a, 0, 0);
    lv_obj_set_style_bg_opa(a, LV_OPA_TRANSP, 0);
    lv_obj_set_style_border_width(a, 0, 0);
    lv_obj_set_style_arc_width(a, width, LV_PART_MAIN);
    lv_obj_set_style_arc_color(a, lv_color_hex(color), LV_PART_MAIN);
    lv_obj_set_style_arc_opa(a, LV_OPA_COVER, LV_PART_MAIN);
    lv_obj_set_style_arc_rounded(a, true, LV_PART_MAIN);
    lv_obj_set_style_arc_width(a, 0, LV_PART_INDICATOR);
    lv_obj_set_style_arc_opa(a, LV_OPA_TRANSP, LV_PART_INDICATOR);
    lv_obj_remove_style(a, NULL, LV_PART_KNOB);
    lv_arc_set_bg_angles(a, from, to);
    lv_arc_set_angles(a, from, to);
    return a;
}
}  // namespace

// 调用前提：已持有 DisplayLockGuard
void LcdDisplay::BuildFace() {
    lv_obj_t* scr = lv_screen_active();

    // ① 最底层：纯黑
    lv_obj_set_style_bg_color(scr, lv_color_hex(0x000000), 0);
    lv_obj_set_style_bg_opa(scr, LV_OPA_COVER, 0);
    if (container_ != nullptr) {
        lv_obj_set_style_bg_opa(container_, LV_OPA_TRANSP, 0);
    }
    if (emoji_box_ != nullptr) {
        lv_obj_add_flag(emoji_box_, LV_OBJ_FLAG_HIDDEN);
    }

    // ② 大黄脸（先建，压在最下）
    const int ball = static_cast<int>(LV_HOR_RES * 0.85f);
    face_ball_ = lv_obj_create(scr);
    lv_obj_remove_flag(face_ball_, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_remove_flag(face_ball_, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_size(face_ball_, ball, ball);
    lv_obj_set_style_radius(face_ball_, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_color(face_ball_, lv_color_hex(kFaceYellow), 0);
    lv_obj_set_style_bg_grad_color(face_ball_, lv_color_hex(kFaceYellow2), 0);
    lv_obj_set_style_bg_grad_dir(face_ball_, LV_GRAD_DIR_VER, 0);
    lv_obj_set_style_bg_opa(face_ball_, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(face_ball_, 0, 0);
    lv_obj_set_style_pad_all(face_ball_, 0, 0);
    lv_obj_set_style_shadow_color(face_ball_, lv_color_hex(kFaceYellow), 0);
    lv_obj_set_style_shadow_width(face_ball_, 28, 0);
    lv_obj_set_style_shadow_spread(face_ball_, 2, 0);
    lv_obj_set_style_shadow_opa(face_ball_, LV_OPA_40, 0);
    lv_obj_align(face_ball_, LV_ALIGN_CENTER, 0, 0);

    // ③ 眼睛：28% × 36%，间距 16px
    face_eye_w_ = static_cast<int>(LV_HOR_RES * 0.28f);  // 67
    face_eye_h_ = static_cast<int>(LV_VER_RES * 0.36f);  // 86
    const int gap = 16;
    const int dx = face_eye_w_ / 2 + gap / 2;             // 41

    face_eye_l_ = face_ellipse(scr, face_eye_w_, face_eye_h_, kFaceInk, false);
    face_eye_r_ = face_ellipse(scr, face_eye_w_, face_eye_h_, kFaceInk, false);
    lv_obj_align(face_eye_l_, LV_ALIGN_CENTER, -dx, -16);
    lv_obj_align(face_eye_r_, LV_ALIGN_CENTER, dx, -16);

    // 高光：12px，偏左上
    face_dot_l_ = face_ellipse(face_eye_l_, 12, 12, 0xFFFFFF, false);
    face_dot_r_ = face_ellipse(face_eye_r_, 12, 12, 0xFFFFFF, false);
    lv_obj_align(face_dot_l_, LV_ALIGN_CENTER, kDotStartX, kBaseY);
    lv_obj_align(face_dot_r_, LV_ALIGN_CENTER, kDotStartX, kBaseY);

    // 笑眼月牙（黑色粗弧，默认隐藏）
    face_arc_l_ = face_arc(scr, face_eye_w_, face_eye_h_, 200, 340, 12, kFaceInk);
    face_arc_r_ = face_arc(scr, face_eye_w_, face_eye_h_, 200, 340, 12, kFaceInk);
    lv_obj_align(face_arc_l_, LV_ALIGN_CENTER, -dx, -16);
    lv_obj_align(face_arc_r_, LV_ALIGN_CENTER, dx, -16);
    lv_obj_add_flag(face_arc_l_, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(face_arc_r_, LV_OBJ_FLAG_HIDDEN);

    // 嘴：粗黑弧线（默认微笑）
    face_mouth_ = face_arc(scr, 96, 96, 35, 145, 7, kFaceInk);
    lv_obj_align(face_mouth_, LV_ALIGN_CENTER, 0, 46);

    // 嘴：O 型（用圆角矩形实现，零额外开销；与弧线互斥显示）
    face_mouth_o_ = face_ellipse(scr, 40, 44, kFaceInk, false);
    lv_obj_align(face_mouth_o_, LV_ALIGN_CENTER, 0, 50);
    lv_obj_add_flag(face_mouth_o_, LV_OBJ_FLAG_HIDDEN);

    // 随机眨眼定时器（周期每次随机重设）
    face_blink_timer_ = lv_timer_create(FaceBlinkTimerCb, 4000, this);

    BuildHud();          // 额头赛博头饰
    BuildLedMirror();    // 板载灯镜像
    SetFaceEyeShape(2);  // 待机：闭眼 ︶ ︶
    // 高光点钉死在左上角，不再游走
}

void LcdDisplay::SetFaceEyeShape(int mode) {
    if (face_eye_l_ == nullptr) return;
    if (mode == 0) {  // 睁眼
        lv_obj_remove_flag(face_eye_l_, LV_OBJ_FLAG_HIDDEN);
        lv_obj_remove_flag(face_eye_r_, LV_OBJ_FLAG_HIDDEN);
        lv_obj_add_flag(face_arc_l_, LV_OBJ_FLAG_HIDDEN);
        lv_obj_add_flag(face_arc_r_, LV_OBJ_FLAG_HIDDEN);
        lv_obj_set_height(face_eye_l_, face_eye_h_);
        lv_obj_set_height(face_eye_r_, face_eye_h_);
        return;
    }
    // 1 = 开心眼睛 ∩（200~340）；2 = 待机闭眼 ︶（20~160）
    const int a = (mode == 1) ? 200 : 20;
    const int b = (mode == 1) ? 340 : 160;
    lv_arc_set_bg_angles(face_arc_l_, a, b);
    lv_arc_set_angles(face_arc_l_, a, b);
    lv_arc_set_bg_angles(face_arc_r_, a, b);
    lv_arc_set_angles(face_arc_r_, a, b);
    lv_obj_add_flag(face_eye_l_, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(face_eye_r_, LV_OBJ_FLAG_HIDDEN);
    lv_obj_remove_flag(face_arc_l_, LV_OBJ_FLAG_HIDDEN);
    lv_obj_remove_flag(face_arc_r_, LV_OBJ_FLAG_HIDDEN);
}

/** 一次眨眼（只做动画，不掷骰子） */
void LcdDisplay::FaceBlinkOnce() {
    if (face_eye_l_ == nullptr || face_arc_l_ == nullptr) return;
    if (!lv_obj_has_flag(face_arc_l_, LV_OBJ_FLAG_HIDDEN)) return;  // 月牙态不眨
    lv_obj_t* eyes[2] = {face_eye_l_, face_eye_r_};
    for (auto* e : eyes) {
        lv_anim_t a;
        lv_anim_init(&a);
        lv_anim_set_var(&a, e);
        lv_anim_set_values(&a, lv_obj_get_height(e), 10);
        lv_anim_set_duration(&a, 85);
        lv_anim_set_playback_duration(&a, 105);
        lv_anim_set_path_cb(&a, lv_anim_path_ease_in_out);
        lv_anim_set_exec_cb(&a, face_anim_height);
        lv_anim_start(&a);
    }
}

/** 眨眼入口：15% 概率排一个“连眨” */
void LcdDisplay::FaceBlinkNow() {
    FaceBlinkOnce();
    if ((esp_random() % 100) < 15) {
        lv_timer_t* d = lv_timer_create(FaceDoubleBlinkCb, 250, this);
        lv_timer_set_repeat_count(d, 1);
    }
}

void LcdDisplay::FaceBlinkTimerCb(lv_timer_t* t) {
    auto* self = static_cast<LcdDisplay*>(lv_timer_get_user_data(t));
    if (self == nullptr) return;
    self->FaceBlinkNow();
    lv_timer_set_period(t, 2500 + static_cast<int>(esp_random() % 3500));  // 2.5~6s
}

void LcdDisplay::FaceDoubleBlinkCb(lv_timer_t* t) {
    auto* self = static_cast<LcdDisplay*>(lv_timer_get_user_data(t));
    if (self != nullptr) self->FaceBlinkOnce();
    lv_timer_delete(t);
}


void LcdDisplay::ApplyFace(const char* emotion) {
    if (face_eye_l_ == nullptr || emotion == nullptr) return;
    std::string e(emotion);
    auto is = [&e](std::initializer_list<const char*> names) {
        for (auto* n : names) {
            if (e == n) return true;
        }
        return false;
    };

    const bool happy = is({"happy", "laughing", "funny", "relaxed", "delicious",
                           "kissy", "loving", "winking", "silly"});
    const bool o_mouth = is({"surprised", "shocked"});
    const bool angry = is({"angry"});
    const bool down = is({"sad", "crying", "sleepy", "embarrassed"});
    const bool think = is({"thinking", "confused"});

    SetFaceEyeShape(happy ? 1 : 0);

    // ===== 嘴型状态机：O 与弧线严格互斥，不留残影 =====
    if (face_mouth_ != nullptr && face_mouth_o_ != nullptr) {
        if (o_mouth) {
            lv_obj_add_flag(face_mouth_, LV_OBJ_FLAG_HIDDEN);      // 藏弧线
            lv_obj_remove_flag(face_mouth_o_, LV_OBJ_FLAG_HIDDEN); // 露 O
            lv_obj_align(face_mouth_o_, LV_ALIGN_CENTER, 0, 50);
        } else {
            lv_obj_add_flag(face_mouth_o_, LV_OBJ_FLAG_HIDDEN);    // 藏 O
            lv_obj_remove_flag(face_mouth_, LV_OBJ_FLAG_HIDDEN);   // 露弧线
            int x = 0, y = 46;
            if (angry) {
                lv_arc_set_bg_angles(face_mouth_, 215, 325);
                lv_arc_set_angles(face_mouth_, 215, 325);
                y = 54;
            } else if (down) {
                lv_arc_set_bg_angles(face_mouth_, 215, 325);
                lv_arc_set_angles(face_mouth_, 215, 325);
                y = 56;
            } else if (happy) {
                lv_arc_set_bg_angles(face_mouth_, 25, 155);
                lv_arc_set_angles(face_mouth_, 25, 155);
                y = 50;
            } else if (think) {
                lv_arc_set_bg_angles(face_mouth_, 30, 140);
                lv_arc_set_angles(face_mouth_, 30, 140);
                x = 14;   // 嘴偏一边
                y = 46;
            } else {
                lv_arc_set_bg_angles(face_mouth_, 35, 145);
                lv_arc_set_angles(face_mouth_, 35, 145);
                y = 46;
            }
            lv_obj_align(face_mouth_, LV_ALIGN_CENTER, x, y);
        }
    }

        // 高光点钉死在左上角：V1.0 冻结，不做任何位置动画
}



/* ================= 赛博头饰：额头几何状态指示器 =================
 * Listen  → 三个点逐个亮
 * Think   → 三个点循环转
 * Run     → 三根高低不同的竖线（声波）
 * Standby → 全部隐藏
 */
namespace {
constexpr int kHudStandby = 0;
constexpr int kHudListen = 1;
constexpr int kHudThink = 2;
constexpr int kHudRun = 3;
constexpr uint32_t kHudInk = 0x3A3A3A;  // 深灰：黄底清楚，黑底也看得见
}  // namespace

void LcdDisplay::BuildHud() {
    lv_obj_t* scr = lv_screen_active();
    const int y = -static_cast<int>(LV_VER_RES * 0.30f);  // 额头，约 -72
    static const int xs[3] = {-20, 0, 20};
    static const int hs[3] = {12, 20, 14};

    for (int i = 0; i < 3; ++i) {
        hud_dot_[i] = lv_obj_create(scr);
        lv_obj_remove_flag(hud_dot_[i], LV_OBJ_FLAG_SCROLLABLE);
        lv_obj_remove_flag(hud_dot_[i], LV_OBJ_FLAG_CLICKABLE);
        lv_obj_set_size(hud_dot_[i], 9, 9);
        lv_obj_set_style_radius(hud_dot_[i], LV_RADIUS_CIRCLE, 0);
        lv_obj_set_style_bg_color(hud_dot_[i], lv_color_hex(kHudInk), 0);
        lv_obj_set_style_bg_opa(hud_dot_[i], LV_OPA_COVER, 0);
        lv_obj_set_style_border_width(hud_dot_[i], 0, 0);
        lv_obj_set_style_shadow_width(hud_dot_[i], 0, 0);
        lv_obj_set_style_pad_all(hud_dot_[i], 0, 0);
        lv_obj_align(hud_dot_[i], LV_ALIGN_CENTER, xs[i], y);
        lv_obj_add_flag(hud_dot_[i], LV_OBJ_FLAG_HIDDEN);
    }
    for (int i = 0; i < 3; ++i) {
        hud_bar_[i] = lv_obj_create(scr);
        lv_obj_remove_flag(hud_bar_[i], LV_OBJ_FLAG_SCROLLABLE);
        lv_obj_remove_flag(hud_bar_[i], LV_OBJ_FLAG_CLICKABLE);
        lv_obj_set_size(hud_bar_[i], 5, hs[i]);
        lv_obj_set_style_radius(hud_bar_[i], 3, 0);
        lv_obj_set_style_bg_color(hud_bar_[i], lv_color_hex(kHudInk), 0);
        lv_obj_set_style_bg_opa(hud_bar_[i], LV_OPA_COVER, 0);
        lv_obj_set_style_border_width(hud_bar_[i], 0, 0);
        lv_obj_set_style_shadow_width(hud_bar_[i], 0, 0);
        lv_obj_set_style_pad_all(hud_bar_[i], 0, 0);
        lv_obj_align(hud_bar_[i], LV_ALIGN_CENTER, xs[i], y);
        lv_obj_add_flag(hud_bar_[i], LV_OBJ_FLAG_HIDDEN);
    }
    hud_mode_ = kHudStandby;
    hud_step_ = 0;
    hud_timer_ = lv_timer_create(HudTimerCb, 320, this);
}

void LcdDisplay::SetHudMode(int mode) {
    if (hud_dot_[0] == nullptr) return;
    hud_mode_ = mode;
    hud_step_ = 0;
    if (mode == kHudStandby) {
        for (int i = 0; i < 3; ++i) {
            lv_obj_add_flag(hud_dot_[i], LV_OBJ_FLAG_HIDDEN);
            lv_obj_add_flag(hud_bar_[i], LV_OBJ_FLAG_HIDDEN);
        }
        return;
    }
    const bool bars = (mode == kHudRun);
    for (int i = 0; i < 3; ++i) {
        if (bars) {
            lv_obj_add_flag(hud_dot_[i], LV_OBJ_FLAG_HIDDEN);
            lv_obj_remove_flag(hud_bar_[i], LV_OBJ_FLAG_HIDDEN);
        } else {
            lv_obj_add_flag(hud_bar_[i], LV_OBJ_FLAG_HIDDEN);
            lv_obj_remove_flag(hud_dot_[i], LV_OBJ_FLAG_HIDDEN);
        }
    }
}

void LcdDisplay::HudTimerCb(lv_timer_t* t) {
    auto* self = static_cast<LcdDisplay*>(lv_timer_get_user_data(t));
    if (self == nullptr || self->hud_mode_ == kHudStandby) return;
    self->hud_step_ = (self->hud_step_ + 1) % 3;
    const int s = self->hud_step_;
    if (self->hud_mode_ == kHudRun) {
        static const int base[3] = {12, 20, 14};
        for (int i = 0; i < 3; ++i) {
            int h = base[i] + ((s + i) % 3) * 3;   // 轻微起伏，像声波
            lv_obj_set_height(self->hud_bar_[i], h);
            lv_obj_align(self->hud_bar_[i], LV_ALIGN_CENTER, (i - 1) * 20,
                         -static_cast<int>(LV_VER_RES * 0.30f));
        }
        return;
    }
    const bool single = (self->hud_mode_ == kHudThink);
    for (int i = 0; i < 3; ++i) {
        if (single) {
            // Think：只有一个点在跑，看起来像在转圈
            if (i == s) {
                lv_obj_remove_flag(self->hud_dot_[i], LV_OBJ_FLAG_HIDDEN);
                lv_obj_set_style_bg_opa(self->hud_dot_[i], LV_OPA_COVER, 0);
            } else {
                lv_obj_add_flag(self->hud_dot_[i], LV_OBJ_FLAG_HIDDEN);
            }
        } else {
            // Listen：三个点都在，交替亮
            lv_obj_remove_flag(self->hud_dot_[i], LV_OBJ_FLAG_HIDDEN);
            lv_obj_set_style_bg_opa(self->hud_dot_[i], (i == s) ? LV_OPA_COVER : LV_OPA_30, 0);
        }
    }
}

/* 状态入口：桥接层 {"type":"status","value":"thinking"}
 * → 额头头饰切换 + 底部极小字 2 秒后自动消失（esp_timer 非阻塞）
 * → Standby 时闭眼 ︶ ︶，屏幕上只剩一张安静的大黄脸
 */
void LcdDisplay::SetStatus(const char* status) {
    if (status == nullptr) return;
    std::string s(status);
    int mode = kHudStandby;
    if (s.find("Listen") != std::string::npos || s.find("listen") != std::string::npos ||
        s.find("聆听") != std::string::npos) {
        mode = kHudListen;
    } else if (s.find("Think") != std::string::npos || s.find("think") != std::string::npos ||
               s.find("思考") != std::string::npos) {
        mode = kHudThink;
    } else if (s.find("Run") != std::string::npos || s.find("Speak") != std::string::npos ||
               s.find("说话") != std::string::npos) {
        mode = kHudRun;
    }

    DisplayLockGuard lock(this);
    SetHudMode(mode);

    if (mode == kHudStandby) {
        SetFaceEyeShape(2);  // 待机闭眼
        if (notification_label_ != nullptr) {
            lv_obj_add_flag(notification_label_, LV_OBJ_FLAG_HIDDEN);
        }
        return;
    }
    // 非待机：底部极小字显示 2 秒
    if (notification_label_ != nullptr) {
        lv_label_set_text(notification_label_, status);
        lv_obj_remove_flag(notification_label_, LV_OBJ_FLAG_HIDDEN);
        if (notification_timer_ != nullptr) {
            esp_timer_stop(notification_timer_);
            esp_timer_start_once(notification_timer_, 2000 * 1000);
        }
    }
}
/* ===== 时间浮字：随机 40~80 秒淡入 3 秒再淡出 ===== */
namespace {
void face_anim_opa(void* obj, int32_t v) {
    lv_obj_set_style_opa(static_cast<lv_obj_t*>(obj), static_cast<lv_opa_t>(v), 0);
}
}  // namespace

void LcdDisplay::ShowTimeBriefly() {
    if (face_time_label_ == nullptr) return;
    time_t now = time(nullptr);
    if (now < 1600000000) return;  // 还没校时，不显示
    struct tm tmv;
    localtime_r(&now, &tmv);
    char buf[8];
    strftime(buf, sizeof(buf), "%H:%M", &tmv);
    lv_label_set_text(face_time_label_, buf);
    lv_obj_remove_flag(face_time_label_, LV_OBJ_FLAG_HIDDEN);

    lv_anim_t a;
    lv_anim_init(&a);
    lv_anim_set_var(&a, face_time_label_);
    lv_anim_set_values(&a, LV_OPA_TRANSP, LV_OPA_COVER);
    lv_anim_set_duration(&a, 400);
    lv_anim_set_path_cb(&a, lv_anim_path_ease_out);
    lv_anim_set_exec_cb(&a, face_anim_opa);
    lv_anim_start(&a);

    lv_timer_t* hold = lv_timer_create(FaceTimeFadeOutCb, 3000, this);
    lv_timer_set_repeat_count(hold, 1);
}

void LcdDisplay::FaceTimeFadeOutCb(lv_timer_t* t) {
    auto* self = static_cast<LcdDisplay*>(lv_timer_get_user_data(t));
    if (self != nullptr && self->face_time_label_ != nullptr) {
        lv_anim_t a;
        lv_anim_init(&a);
        lv_anim_set_var(&a, self->face_time_label_);
        lv_anim_set_values(&a, LV_OPA_COVER, LV_OPA_TRANSP);
        lv_anim_set_duration(&a, 500);
        lv_anim_set_path_cb(&a, lv_anim_path_ease_in);
        lv_anim_set_exec_cb(&a, face_anim_opa);
        lv_anim_start(&a);
    }
    lv_timer_delete(t);
}

void LcdDisplay::FaceTimeTimerCb(lv_timer_t* t) {
    auto* self = static_cast<LcdDisplay*>(lv_timer_get_user_data(t));
    if (self != nullptr) self->ShowTimeBriefly();
    lv_timer_set_period(t, 40000 + static_cast<int>(esp_random() % 40000));  // 40~80s
}


/* ================= 板载呼吸灯 · 屏幕镜像 =================
 * 封装后看不见板子，所以把 GPIO48 那颗 WS2812 的语义搬到屏幕右上角：
 *   待机        → 熄灭
 *   连接/激活   → 蓝色（激活慢闪 500ms，升级快闪 100ms）
 *   聆听        → 红色（检到人声变亮，跟板载灯同一判断）
 *   说话/提示   → 绿色
 * 用 120ms 的统一节拍做闪烁，不额外开定时器
 */
namespace {
constexpr uint32_t kLedBlue = 0x2E7BFF;
constexpr uint32_t kLedGreen = 0x2FD46A;
constexpr uint32_t kLedRedLo = 0x8A2020;
constexpr uint32_t kLedRedHi = 0xFF3B3B;
}  // namespace

void LcdDisplay::BuildLedMirror() {
    // 屏幕最上面两端排三个灯，不去占表情区域：
    //   左端 x=10  红常亮   = 电源（板子在跑，固件推断，非物理红灯照抄）
    //   右端 x=-28 绿/灰    = 网络（WiFi 连上=绿，没连=灰）
    //   右端 x=-10 跟随板载 = 固件控制的 WS2812(GPIO48) 真实颜色与闪烁
    // 注意：板上的红色/蓝色常亮灯是硬连线，固件读不到；这里只镜像能读到的信息。
    // 屏幕是「复刻」，不是「解读」：颜色与闪法必须和 single_led.cc 完全一致，
    //       不许为了好看的语义去改（改过一次，结果屏幕上蓝闪、板子上绿闪）。
    const int top_y = 10;
    const int dot_size = 9;
    // 一拍 100ms：快闪 1 拍亮/灭 ≈ 100ms，慢闪 5 拍 ≈ 500ms，正好对齐物理灯的节奏
    static constexpr int kLedTickMs = 100;

    led_pwr_ = lv_obj_create(lv_screen_active());
    led_net_ = lv_obj_create(lv_screen_active());
    led_dot_ = lv_obj_create(lv_screen_active());

    struct { lv_obj_t* dot; uint32_t color; int x; int size; bool corner; } cfg[3] = {
        {led_pwr_, 0xB01020,  10, dot_size, false},   // 左端：电源
        {led_net_, 0x22C55E, -28, dot_size, false},   // 右端：网络
        {led_dot_, kLedBlue, -10, 11, false},         // 右端：板载灯（稍大，主状态）
    };

    for (int i = 0; i < 3; i++) {
        lv_obj_t* dot = cfg[i].dot;
        lv_obj_remove_flag(dot, LV_OBJ_FLAG_SCROLLABLE);
        lv_obj_remove_flag(dot, LV_OBJ_FLAG_CLICKABLE);
        lv_obj_set_size(dot, cfg[i].size, cfg[i].size);
        lv_obj_set_style_radius(dot, LV_RADIUS_CIRCLE, 0);
        lv_obj_set_style_bg_color(dot, lv_color_hex(cfg[i].color), 0);
        lv_obj_set_style_bg_opa(dot, LV_OPA_COVER, 0);
        lv_obj_set_style_border_width(dot, 0, 0);
        lv_obj_set_style_pad_all(dot, 0, 0);
        lv_obj_set_style_shadow_color(dot, lv_color_hex(cfg[i].color), 0);
        lv_obj_set_style_shadow_width(dot, 8, 0);
        lv_obj_set_style_shadow_spread(dot, 2, 0);
        lv_obj_set_style_shadow_opa(dot, LV_OPA_70, 0);
        if (cfg[i].x >= 0) {
            lv_obj_align(dot, LV_ALIGN_TOP_LEFT, cfg[i].x, top_y);
        } else {
            lv_obj_align(dot, LV_ALIGN_TOP_RIGHT, cfg[i].x, top_y);
        }
        if (i > 0) {
            lv_obj_add_flag(dot, LV_OBJ_FLAG_HIDDEN);   // 网络/状态灯先隐藏，等定时器点亮
        }
    }
    led_tick_ = 0;
    led_timer_ = lv_timer_create(LedMirrorTimerCb, kLedTickMs, this);
}

void LcdDisplay::LedMirrorTimerCb(lv_timer_t* t) {
    auto* self = static_cast<LcdDisplay*>(lv_timer_get_user_data(t));
    if (self == nullptr || self->led_dot_ == nullptr) return;

    self->led_tick_++;

    // ---- 中间：网络灯。每 16 拍（约 2 秒）查一次，避免频繁调用 ----
    if (self->led_net_ != nullptr && (self->led_tick_ % 16) == 0) {
        wifi_ap_record_t ap = {};
        self->led_wifi_ok_ = (esp_wifi_sta_get_ap_info(&ap) == ESP_OK);
    }
    if (self->led_net_ != nullptr) {
        uint32_t nc = self->led_wifi_ok_ ? 0x22C55E : 0x3A3A3A;   // 绿 / 灰
        lv_obj_set_style_bg_color(self->led_net_, lv_color_hex(nc), 0);
        lv_obj_set_style_shadow_color(self->led_net_, lv_color_hex(nc), 0);
        lv_obj_set_style_shadow_width(self->led_net_, self->led_wifi_ok_ ? 8 : 0, 0);
        lv_obj_remove_flag(self->led_net_, LV_OBJ_FLAG_HIDDEN);
    }

    // ---- 下面：状态灯 = 板载 WS2812(GPIO48) 的复刻 ----
    // 真值表的唯一来源：main/led/single_led.cc 的 SingleLed::OnStateChanged()。
    //   空闲           熄灭
    //   连接中          蓝 常亮
    //   在听 / 音频自测  红 常亮（检测到说话声更亮）
    //   在说 / 播报      绿 常亮
    //   激活中          绿 慢闪 500ms
    //   升级中          绿 快闪 100ms
    //   启动中          蓝 快闪 100ms
    //   WiFi 配置中     蓝 慢闪 500ms
    // 1 拍 = kLedTickMs(100ms)，所以 blink_period=1 → 快闪，=5 → 慢闪。
    auto& app = Application::GetInstance();
    uint32_t color = 0;
    int blink_period = 0;  // 0 = 常亮；n = 亮 n 拍 / 灭 n 拍
    bool state_visible = true;
    switch (app.GetDeviceState()) {
        case kDeviceStateStarting:
            color = kLedBlue;               // 蓝 快闪
            blink_period = 1;
            break;
        case kDeviceStateWifiConfiguring:
            color = kLedBlue;               // 蓝 慢闪
            blink_period = 5;
            break;
        case kDeviceStateIdle:
            state_visible = false;          // 板载灯在空闲时是灭的，屏幕也跟着灭
            break;
        case kDeviceStateConnecting:
            color = kLedBlue;               // 蓝 常亮
            break;
        case kDeviceStateListening:
        case kDeviceStateAudioTesting:
            color = app.IsVoiceDetected() ? kLedRedHi : kLedRedLo;
            break;
        case kDeviceStateSpeaking:
        case kDeviceStateNotifying:
            color = kLedGreen;              // 绿 常亮
            break;
        case kDeviceStateUpgrading:
            color = kLedGreen;              // 绿 快闪
            blink_period = 1;
            break;
        case kDeviceStateActivating:
            color = kLedGreen;              // 绿 慢闪（与"在说"同色，靠闪法区分）
            blink_period = 5;
            break;
        default:
            state_visible = false;
            break;
    }

    if (state_visible && blink_period > 0 && ((self->led_tick_ / blink_period) % 2) != 0) {
        state_visible = false;              // 闪烁的暗半周期
    }
    if (!state_visible) {
        lv_obj_add_flag(self->led_dot_, LV_OBJ_FLAG_HIDDEN);
        return;
    }
    lv_obj_set_style_bg_color(self->led_dot_, lv_color_hex(color), 0);
    lv_obj_set_style_shadow_color(self->led_dot_, lv_color_hex(color), 0);
    lv_obj_remove_flag(self->led_dot_, LV_OBJ_FLAG_HIDDEN);
}
/* ===== 字幕样式统一入口：无底框、淡青带阴影、贴屏幕最底 ===== */
void LcdDisplay::UpdateSubtitleStyle() {
    if (bottom_bar_ != nullptr) {
        lv_obj_set_style_bg_opa(bottom_bar_, LV_OPA_TRANSP, 0);   // 彻底去掉所有底框
        lv_obj_set_style_border_width(bottom_bar_, 0, 0);
        lv_obj_set_style_pad_all(bottom_bar_, 0, 0);
        lv_obj_set_width(bottom_bar_, LV_HOR_RES);
        lv_obj_align(bottom_bar_, LV_ALIGN_BOTTOM_MID, 0, 0);     // 压到最底
    }
    if (chat_message_label_ != nullptr) {
        lv_obj_set_style_text_color(chat_message_label_, lv_color_hex(0xD8FFFF), 0);  // 淡青
        lv_obj_set_style_text_opa(chat_message_label_, LV_OPA_90, 0);
        lv_obj_set_style_shadow_color(chat_message_label_, lv_color_hex(0x000000), 0);
        lv_obj_set_style_shadow_width(chat_message_label_, 5, 0);
        lv_obj_set_style_shadow_opa(chat_message_label_, LV_OPA_70, 0);
    }
}

bool LcdDisplay::SetEmotion(const char* emotion) {
    if (!setup_ui_called_) {
        ESP_LOGW(TAG, "SetEmotion('%s') called before SetupUI() - emotion will not be displayed!",
                 emotion);
    }
    if (emoji_image_ == nullptr) {
        if (setup_ui_called_) {
            ESP_LOGW(TAG,
                     "SetEmotion('%s') failed: emoji_image_ is nullptr (SetupUI() was called but "
                     "emoji image not created)",
                     emotion);
        }
        return false;
    }

    // 大肥鱼：所有情绪都走代码绘制的几何脸，不查图片资源
    if (face_eye_l_ != nullptr) {
        DisplayLockGuard lock(this);
        ApplyFace(emotion);
        return true;
    }

    auto emoji_collection = static_cast<LvglTheme*>(current_theme_)->emoji_collection();
    auto image = emoji_collection != nullptr ? emoji_collection->GetEmojiImage(emotion) : nullptr;
    if (image == nullptr) {
        auto lvgl_theme = static_cast<LvglTheme*>(current_theme_);
        const char* utf8 = noto_emoji_get_utf8(emotion);
        const lv_font_t* emotion_font = lvgl_theme->emoji_font()->font();
        if (utf8 == nullptr) {
            utf8 = material_symbols_get_utf8(emotion);
            emotion_font = lvgl_theme->large_icon_font()->font();
        }
        if (utf8 == nullptr || emoji_label_ == nullptr) {
            // No image and no glyph for this name: nothing was shown for the request.
            return false;
        }
        DisplayLockGuard lock(this);
        if (gif_controller_) {
            gif_controller_->Stop();
            gif_controller_.reset();
        }
        lv_obj_set_style_text_font(emoji_label_, emotion_font, 0);
        lv_label_set_text(emoji_label_, utf8);
        lv_obj_add_flag(emoji_image_, LV_OBJ_FLAG_HIDDEN);
        lv_obj_remove_flag(emoji_label_, LV_OBJ_FLAG_HIDDEN);
        // The glyph is this emotion's own, from noto_emoji or material_symbols, not a
        // stand-in - so the request was honoured.
        return true;
    }

    DisplayLockGuard lock(this);
    // Stop any running GIF animation in the same lock scope as setting new image
    // to prevent LVGL from accessing freed image data between operations
    if (gif_controller_) {
        gif_controller_->Stop();
        gif_controller_.reset();
    }
    bool shown = false;
    if (image->IsGif()) {
        // Create new GIF controller
        gif_controller_ = std::make_unique<LvglGif>(image->image_dsc());

        if (gif_controller_->IsLoaded()) {
            // Set up frame update callback
            gif_controller_->SetFrameCallback(
                [this]() { lv_image_set_src(emoji_image_, gif_controller_->image_dsc()); });

            // Set initial frame and start animation
            lv_image_set_src(emoji_image_, gif_controller_->image_dsc());
            // 大肥鱼：动态表情满屏（240x240 素材铺满 240x240 屏）
            lv_image_set_scale(emoji_image_, 256);
            gif_controller_->Start();

            // Show GIF, hide others
            lv_obj_add_flag(emoji_label_, LV_OBJ_FLAG_HIDDEN);
            lv_obj_remove_flag(emoji_image_, LV_OBJ_FLAG_HIDDEN);
            shown = true;
        } else {
            // The collection had an image for this emotion but it would not decode, so
            // nothing is on screen for the request.
            ESP_LOGE(TAG, "Failed to load GIF for emotion: %s", emotion);
            gif_controller_.reset();
        }
    } else {
        lv_image_set_src(emoji_image_, image->image_dsc());
        lv_obj_add_flag(emoji_label_, LV_OBJ_FLAG_HIDDEN);
        lv_obj_remove_flag(emoji_image_, LV_OBJ_FLAG_HIDDEN);
        shown = true;
    }

#if CONFIG_USE_WECHAT_MESSAGE_STYLE
    // In WeChat message style, if emotion is neutral, don't display it
    uint32_t child_count = lv_obj_get_child_cnt(content_);
    if (strcmp(emotion, "neutral") == 0 && child_count > 0) {
        // Stop GIF animation if running
        if (gif_controller_) {
            gif_controller_->Stop();
            gif_controller_.reset();
        }

        lv_obj_add_flag(emoji_image_, LV_OBJ_FLAG_HIDDEN);
        lv_obj_add_flag(emoji_label_, LV_OBJ_FLAG_HIDDEN);
    }
#endif
    // The WeChat style deliberately hides a neutral emotion. That is a choice about
    // presentation, not a failure to honour the request, so `shown` stands as it was.
    return shown;
}

void LcdDisplay::SetTheme(Theme* theme) {
    DisplayLockGuard lock(this);

    auto lvgl_theme = static_cast<LvglTheme*>(theme);

    // Get the active screen
    lv_obj_t* screen = lv_screen_active();

    // Set font
    auto text_font = lvgl_theme->text_font()->font();
    auto icon_font = lvgl_theme->icon_font()->font();
    auto large_icon_font = lvgl_theme->large_icon_font()->font();

    if (text_font->line_height >= 40) {
        lv_obj_set_style_text_font(mute_label_, large_icon_font, 0);
        lv_obj_set_style_text_font(battery_label_, large_icon_font, 0);
        lv_obj_set_style_text_font(network_label_, large_icon_font, 0);
    } else {
        lv_obj_set_style_text_font(mute_label_, icon_font, 0);
        lv_obj_set_style_text_font(battery_label_, icon_font, 0);
        lv_obj_set_style_text_font(network_label_, icon_font, 0);
    }

    // Set parent text color
    lv_obj_set_style_text_font(screen, text_font, 0);
    lv_obj_set_style_text_color(screen, lvgl_theme->text_color(), 0);

    // Set background image
    if (lvgl_theme->background_image() != nullptr) {
        lv_obj_set_style_bg_image_src(container_, lvgl_theme->background_image()->image_dsc(), 0);
    } else {
        lv_obj_set_style_bg_image_src(container_, nullptr, 0);
        lv_obj_set_style_bg_color(container_, lvgl_theme->background_color(), 0);
    }

    // Update top bar background color with 50% opacity
    if (top_bar_ != nullptr) {
        lv_obj_set_style_bg_opa(top_bar_, LV_OPA_TRANSP, 0);
        lv_obj_set_style_bg_color(top_bar_, lvgl_theme->background_color(), 0);
    }

    // Update status bar elements
    lv_obj_set_style_text_color(network_label_, lvgl_theme->text_color(), 0);
    lv_obj_set_style_text_color(status_label_, lvgl_theme->text_color(), 0);
    lv_obj_set_style_text_color(notification_label_, lvgl_theme->text_color(), 0);
    lv_obj_set_style_text_color(mute_label_, lvgl_theme->text_color(), 0);
    lv_obj_set_style_text_color(battery_label_, lvgl_theme->text_color(), 0);
    lv_obj_set_style_text_color(emoji_label_, lvgl_theme->text_color(), 0);

    // If we have the chat message style, update all message bubbles
#if CONFIG_USE_WECHAT_MESSAGE_STYLE
    // Set content background opacity
    lv_obj_set_style_bg_opa(content_, LV_OPA_TRANSP, 0);

    // Iterate through all children of content (message containers or bubbles)
    uint32_t child_count = lv_obj_get_child_cnt(content_);
    for (uint32_t i = 0; i < child_count; i++) {
        lv_obj_t* obj = lv_obj_get_child(content_, i);
        if (obj == nullptr)
            continue;

        lv_obj_t* bubble = nullptr;

        // Check if this object is a container or bubble
        // If it's a container (user or system message), get its child as bubble
        // If it's a bubble (assistant message), use it directly
        if (lv_obj_get_child_cnt(obj) > 0) {
            // Might be a container, check if it's a user or system message container
            // User and system message containers are transparent
            lv_opa_t bg_opa = lv_obj_get_style_bg_opa(obj, LV_PART_MAIN);
            if (bg_opa == LV_OPA_TRANSP) {
                // This is a user or system message container
                bubble = lv_obj_get_child(obj, 0);
            } else {
                // This might be an assistant message bubble itself
                bubble = obj;
            }
        } else {
            // No child elements, might be other UI elements, skip
            continue;
        }

        if (bubble == nullptr)
            continue;

        // Use saved user data to identify bubble type
        void* bubble_type_ptr = lv_obj_get_user_data(bubble);
        if (bubble_type_ptr != nullptr) {
            const char* bubble_type = static_cast<const char*>(bubble_type_ptr);

            // Apply correct color based on bubble type
            if (strcmp(bubble_type, "user") == 0) {
                lv_obj_set_style_bg_color(bubble, lvgl_theme->user_bubble_color(), 0);
            } else if (strcmp(bubble_type, "assistant") == 0) {
                lv_obj_set_style_bg_color(bubble, lvgl_theme->assistant_bubble_color(), 0);
            } else if (strcmp(bubble_type, "system") == 0) {
                lv_obj_set_style_bg_color(bubble, lvgl_theme->system_bubble_color(), 0);
            } else if (strcmp(bubble_type, "image") == 0) {
                lv_obj_set_style_bg_color(bubble, lvgl_theme->system_bubble_color(), 0);
            }

            // Update border color
            lv_obj_set_style_border_color(bubble, lvgl_theme->border_color(), 0);

            // Update text color for the message
            if (lv_obj_get_child_cnt(bubble) > 0) {
                lv_obj_t* text = lv_obj_get_child(bubble, 0);
                if (text != nullptr) {
                    // Set text color based on bubble type
                    if (strcmp(bubble_type, "system") == 0) {
                        lv_obj_set_style_text_color(text, lvgl_theme->system_text_color(), 0);
                    } else {
                        lv_obj_set_style_text_color(text, lvgl_theme->text_color(), 0);
                    }
                }
            }
        } else {
            ESP_LOGW(TAG, "child[%lu] Bubble type is not found", i);
        }
    }
#else
    // Simple UI mode - just update the main chat message
    if (chat_message_label_ != nullptr) {
        lv_obj_set_style_text_color(chat_message_label_, lvgl_theme->text_color(), 0);
    }

    if (emoji_label_ != nullptr) {
        lv_obj_set_style_text_color(emoji_label_, lvgl_theme->text_color(), 0);
    }

    // Update bottom bar background color with 50% opacity
    if (bottom_bar_ != nullptr) {
        lv_obj_set_style_bg_opa(bottom_bar_, LV_OPA_TRANSP, 0);
        lv_obj_set_style_bg_color(bottom_bar_, lvgl_theme->background_color(), 0);
    }
#endif

    // Update low battery popup
    lv_obj_set_style_bg_color(low_battery_popup_, lvgl_theme->low_battery_color(), 0);

    // No errors occurred. Save theme to settings
    Display::SetTheme(lvgl_theme);
}

void LcdDisplay::SetHideSubtitle(bool hide) {
    DisplayLockGuard lock(this);
    hide_subtitle_ = hide;

    // Immediately update UI visibility based on the setting
    if (bottom_bar_ != nullptr) {
        if (hide) {
            lv_obj_add_flag(bottom_bar_, LV_OBJ_FLAG_HIDDEN);
        } else {
            // Only show if there is actual content to display
            const char* text =
                (chat_message_label_ != nullptr) ? lv_label_get_text(chat_message_label_) : nullptr;
            if (text != nullptr && text[0] != '\0') {
                lv_obj_remove_flag(bottom_bar_, LV_OBJ_FLAG_HIDDEN);
            }
        }
    }
}
