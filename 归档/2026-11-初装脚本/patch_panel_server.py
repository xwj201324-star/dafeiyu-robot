import os, re
p = r'C:\Users\Ayan\Desktop\大肥鱼\robot\relay\xiaozhi-server.mjs'
s = open(p, encoding='utf-8').read()
log = []

# 1) 引入控制台模块
if 'xiaozhi-panel.mjs' not in s:
    s = s.replace("import { fileURLToPath } from 'node:url'",
                  "import { fileURLToPath } from 'node:url'\nimport { loadCfg, state, setOnline, recordTurn } from './xiaozhi-panel.mjs'", 1)
    log.append('引入 panel 模块')

# 2) VAD 用配置
old_vad = """      rmsHist.push(rms); if (rmsHist.length > 40) rmsHist.shift()
      const sorted = [...rmsHist].sort((a, b) => a - b)
      const floor = sorted[Math.floor(sorted.length * 0.25)] || 0
      const th = Math.max(900, floor * 2.2)"""
new_vad = """      const C = loadCfg()
      rmsHist.push(rms); if (rmsHist.length > 40) rmsHist.shift()
      const sorted = [...rmsHist].sort((a, b) => a - b)
      const floor = sorted[Math.floor(sorted.length * 0.25)] || 0
      const th = Math.max(Number(C.vadMinThreshold) || 900, floor * (Number(C.vadFloorMul) || 2.2))"""
if old_vad in s:
    s = s.replace(old_vad, new_vad); log.append('VAD 接配置')
else:
    log.append('!! VAD 片段没匹配')

old_trig = "      if (quietMs >= 900 && energyFrames > 8) finish()"
new_trig = "      if (quietMs >= (Number(C.silenceMs) || 900) && energyFrames >= (Number(C.minSpeechFrames) || 8)) finish()"
if old_trig in s:
    s = s.replace(old_trig, new_trig); log.append('静音阈值接配置')
else:
    log.append('!! 触发片段没匹配')

# 3) TTS 编码参数接配置
old_ff = "    '-ac', '1', '-ar', '24000', '-c:a', 'libopus', '-b:a', '32k', '-frame_duration', '60', ogg], 120000)"
new_ff = "    '-ac', '1', '-ar', String(loadCfg().ttsSampleRate || 24000), '-c:a', 'libopus', '-b:a', String(loadCfg().ttsBitrate || '32k'), '-frame_duration', '60', ogg], 120000)"
if old_ff in s:
    s = s.replace(old_ff, new_ff); log.append('TTS 参数接配置')
else:
    log.append('!! ffmpeg 片段没匹配')

# 4) 休眠词接配置
old_sleep = "      const sleepWords = /休眠|睡觉|睡吧|退下|休息吧|不聊了|再见/"
new_sleep = """      const C2 = loadCfg()
      const words = (C2.sleepWords || []).map((w) => String(w).trim()).filter(Boolean)
      const sleepWords = new RegExp(words.length ? words.map((w) => w.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&')).join('|') : '休眠')"""
if old_sleep in s:
    s = s.replace(old_sleep, new_sleep); log.append('休眠词接配置')
else:
    log.append('!! 休眠词片段没匹配')

# 5) 记录在线状态
s = s.replace("  log('设备连上', req.socket.remoteAddress)",
              "  log('设备连上', req.socket.remoteAddress)\n  setOnline(true, String(req.socket.remoteAddress || '').replace('::ffff:', ''))", 1)
s = s.replace("  ws.on('close', () => log('设备断开'))",
              "  ws.on('close', () => { log('设备断开'); setOnline(false) })", 1)

# 6) 记录每轮对话
old_rec = "      log('已回复：', reply.slice(0, 30))"
new_rec = """      log('已回复：', reply.slice(0, 30))
      try {
        recordTurn({
          at: Date.now(), heard: r.heard || '', reply: reply.slice(0, 200),
          asrMs: Number(r.tAsr || 0) + Number(r.tConv || 0), totalMs: Date.now() - t0, sleep: wantSleep,
        })
      } catch {}"""
if old_rec in s:
    s = s.replace(old_rec, new_rec, 1); log.append('记录对话')
else:
    log.append('!! 记录片段没匹配')

# 7) finish() 开头记 t0 和 busy 状态
s = s.replace("    busy = true; listening = false\n    log('识别中…'", "    busy = true; listening = false; state.busy = true\n    const t0 = Date.now()\n    log('识别中…'", 1)
s = s.replace("    } finally { busy = false }", "    } finally { busy = false; state.busy = false }", 1)

open(p, 'w', encoding='utf-8', newline='').write(s)
print('\n'.join(log))
