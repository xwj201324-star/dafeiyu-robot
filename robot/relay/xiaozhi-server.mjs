// 小智兼容服务端（可作为独立进程，也可挂到现有中继上）
// 独立运行： node xiaozhi-server.mjs
// 被中继复用： import { otaPayload, wss, handleUpgrade, IP } from './xiaozhi-server.mjs'
//
// 流程：设备推 Opus → 解码 → 简单 VAD → 转 wav → 调本地中继 /listen（她的大脑）
//       → 拿回 mp3 → ffmpeg 转 16k PCM → Opus 编码 → 推回设备

import http from 'node:http'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawn } from 'node:child_process'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { loadCfg, state, setOnline, recordTurn } from './xiaozhi-panel.mjs'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const require2 = createRequire('D:\\Aurabot\\work\\esp32\\nodedeps\\index.js')

let WebSocketServer = null
let OpusScript = null
try {
  const wsMod = require2('ws')
  WebSocketServer = wsMod.WebSocketServer || wsMod.Server
} catch (e) { console.error('缺少 ws 模块：', e.message) }
try {
  OpusScript = require2('opusscript')
} catch (e) { console.error('缺少 opusscript 模块：', e.message) }

const RELAY = String(process.env.XZ_RELAY || 'http://127.0.0.1:8765').replace(/\/+$/, '')
const FFMPEG = process.env.FFMPEG_BIN || 'D:\\Aurabot\\rvc\\bin\\ffmpeg.exe'
const WORK = 'D:\\Aurabot\\work\\esp32\\audio'
fs.mkdirSync(WORK, { recursive: true })

function readRelayToken() {
  try { return fs.readFileSync(path.join(HERE, 'relay-token.txt'), 'utf8').trim() } catch { return '' }
}
const TOKEN = readRelayToken()

export function lanIp() {
  const all = []
  for (const list of Object.values(os.networkInterfaces())) {
    for (const n of list || []) {
      if ((n.family === 'IPv4' || n.family === 4) && !n.internal) all.push(n.address)
    }
  }
  const lan = all.find((a) => /^192\.168\./.test(a))
    || all.find((a) => /^10\./.test(a))
    || all.find((a) => /^172\.(1[6-9]|2\d|3[01])\./.test(a))
  return lan || all.find((a) => !/^(198\.1[89]|169\.254)\./.test(a)) || '127.0.0.1'
}
export const IP = lanIp()
const WS_PORT = Number(process.env.XZ_PORT || 8765)
const log = (...a) => console.log('[xz]', ...a)

export function otaPayload(port = WS_PORT) {
  return {
    websocket: { url: `ws://${IP}:${port}/xiaozhi/v1/`, token: '', version: 1 },
    server_time: { timestamp: Date.now(), timezone_offset: 480 },
  }
}

// ---------------- 音频工具 ----------------
function pcmToWav(pcm, sampleRate = 16000) {
  const header = Buffer.alloc(44)
  header.write('RIFF', 0); header.writeUInt32LE(36 + pcm.length, 4); header.write('WAVE', 8)
  header.write('fmt ', 12); header.writeUInt32LE(16, 16); header.writeUInt16LE(1, 20)
  header.writeUInt16LE(1, 22); header.writeUInt32LE(sampleRate, 24)
  header.writeUInt32LE(sampleRate * 2, 28); header.writeUInt16LE(2, 32)
  header.writeUInt16LE(16, 34); header.write('data', 36); header.writeUInt32LE(pcm.length, 40)
  return Buffer.concat([header, pcm])
}

function run(cmd, args, timeoutMs = 120000) {
  return new Promise((resolve, reject) => {
    const p = spawn(cmd, args)
    let err = ''
    p.stderr.on('data', (d) => { err += d })
    const t = setTimeout(() => { try { p.kill() } catch {} ; reject(new Error('超时')) }, timeoutMs)
    p.on('error', (e) => { clearTimeout(t); reject(e) })
    p.on('close', (code) => { clearTimeout(t); code === 0 ? resolve() : reject(new Error(err.slice(0, 200) || ('exit ' + code))) })
  })
}

async function mp3ToPcm16(mp3Path) {
  const out = path.join(WORK, 'tts-' + Date.now() + '.raw')
  await run(FFMPEG, ['-hide_banner', '-loglevel', 'error', '-y', '-i', mp3Path, '-ac', '1', '-ar', '16000', '-f', 's16le', out], 60000)
  const buf = fs.readFileSync(out)
  try { fs.unlinkSync(out) } catch {}
  return buf
}


/** mp3 → Opus 包数组（用 ffmpeg 编码，避免 opusscript 编码失真） */
async function mp3ToOpusPackets(mp3Path) {
  const ogg = path.join(WORK, 'tts-' + Date.now() + '.ogg')
  await run(FFMPEG, ['-hide_banner', '-loglevel', 'error', '-y', '-i', mp3Path,
    '-ac', '1', '-ar', String(OUT_RATE), '-af', 'atempo=' + String((loadCfg().ttsTempo ?? 1.12)), '-c:a', 'libopus', '-b:a', String(loadCfg().ttsBitrate || '32k'), '-frame_duration', '60', ogg], 120000)
  const buf = fs.readFileSync(ogg)
  try { fs.unlinkSync(ogg) } catch {}
  const packets = []
  let cur = []
  let pos = 0
  while (pos + 27 <= buf.length) {
    if (buf.toString('ascii', pos, pos + 4) !== 'OggS') { pos++; continue }
    const segCount = buf[pos + 26]
    let q = pos + 27
    const segs = []
    for (let i = 0; i < segCount; i++) segs.push(buf[q + i])
    q += segCount
    const payloadLen = segs.reduce((a, b) => a + b, 0)
    const payload = buf.subarray(q, q + payloadLen)
    let off = 0
    for (const sg of segs) {
      cur.push(payload.subarray(off, off + sg))
      off += sg
      if (sg < 255) { packets.push(Buffer.concat(cur)); cur = [] }
    }
    pos = q + payloadLen
  }
  return packets.filter((x) => !(x.length >= 8 && x.toString('ascii', 0, 8) === 'OpusHead')
    && !(x.length >= 8 && x.toString('ascii', 0, 8) === 'OpusTags'))
}


// 垫场句：预先编好的「嗯…」Opus 包，说完立刻放，掩盖识别和模型的等待
let FILLER_PACKETS = []
let fillerSeq = -1

// 命令类预合成回复：同一段「阿yan3」MiMo 克隆样本合成的，音色不变，命中就 0 毫秒开口
const REPLY_DIR = path.join(process.env.USERPROFILE || '', '.dsh', 'plugins-data', 'aurabot', 'modules-data', 'robot', 'reply')
const REPLY_PACKETS = {}
const REPLY_KEYS = { forward: 'fwd', backward: 'back', left: 'left', right: 'right', stop: 'stop' }
async function buildReplies() {
  try {
    if (!fs.existsSync(REPLY_DIR)) { console.log('[xz] 没有预合成回复目录'); return }
    for (const f of fs.readdirSync(REPLY_DIR).filter((x) => /\.mp3$/i.test(x))) {
      const group = f.replace(/\.mp3$/i, '').replace(/\d+$/, '')
      const pkt = await mp3ToOpusPackets(path.join(REPLY_DIR, f))
      if (pkt.length) (REPLY_PACKETS[group] = REPLY_PACKETS[group] || []).push(pkt)
    }
    console.log('[xz] 预合成回复就绪', Object.keys(REPLY_PACKETS).map((k) => k + ':' + REPLY_PACKETS[k].length).join(' '))
  } catch (e) { console.log('[xz] 预合成回复构建失败', e.message) }
}
function pickReplyCmd(group) {
  const list = REPLY_PACKETS[group]
  if (!list || !list.length) return null
  return list[Math.floor(Math.random() * list.length)]
}

// ---------------- 录音模式 ----------------
// 默认走指令模式：短窗口 + 快收尾，移动指令才快。
// 要聊天时说「对话模式」切过去（对话模式最长 10 秒，等噪声多）
let recMode = 'cmd'
let recModeAt = Date.now()
const CMD_WINDOW_MS = 2500     // 指令模式窗口：留出按完键到开口的犹豫时间
const CMD_SILENCE_MS = 450     // 说完 0.45 秒就收尾，不等 1.2 秒
const CMD_MODE_TTL = 45000
const FILLER_DIR = path.join(process.env.USERPROFILE || '', '.dsh', 'plugins-data', 'aurabot', 'modules-data', 'robot', 'filler')
async function buildFillers() {
  try {
    if (!fs.existsSync(FILLER_DIR)) { console.log('[xz] 没有垫场句目录'); return }
    const files = fs.readdirSync(FILLER_DIR).filter((f) => /\.(mp3|wav|ogg)$/i.test(f))
    for (const f of files.slice(0, 6)) {
      const pkt = await mp3ToOpusPackets(path.join(FILLER_DIR, f))
      if (pkt.length) FILLER_PACKETS.push(pkt)
    }
    console.log('[xz] 垫场句就绪', FILLER_PACKETS.length, '条')
  } catch (e) { console.log('[xz] 垫场句构建失败', e.message) }
}

async function askDsh(wavBuf) {
  const url = RELAY + '/listen' + (TOKEN ? '?token=' + encodeURIComponent(TOKEN) : '')
  const r = await fetch(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ audio: wavBuf.toString('base64') }),
    signal: AbortSignal.timeout(180000),
  })
  const text = await r.text()
  try { return JSON.parse(text) } catch { return { ok: false, error: 'relay 非 JSON' } }
}

// 只识别，不调大模型 —— 拿到文字就能立刻让设备动作
async function askAsr(wavBuf, signal) {
  const url = RELAY + '/asr' + (TOKEN ? '?token=' + encodeURIComponent(TOKEN) : '')
  const r = await fetch(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ audio: wavBuf.toString('base64') }),
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(120000)]) : AbortSignal.timeout(120000),
  })
  const text = await r.text()
  try { return JSON.parse(text) } catch { return { ok: false, error: 'asr 非 JSON' } }
}

// 已经有文字了，直接要她的回复
async function askChat(heard, signal) {
  const url = RELAY + '/chat' + (TOKEN ? '?token=' + encodeURIComponent(TOKEN) : '')
  const r = await fetch(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ text: heard }),
    // 设备一按 BOOT 就 abort 掉，别把整台设备锁在 45 秒里
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(45000)]) : AbortSignal.timeout(45000),
  })
  const text = await r.text()
  try { return JSON.parse(text) } catch { return { ok: false, error: 'chat 非 JSON' } }
}

// ---------------- WebSocket 会话 ----------------
const SAMPLE_RATE = 16000
// 设备喇叭跑 24kHz。按 24k 编码就不用它在板子上重采样（重采样失败会变速变调，听起来像胡话）
const OUT_RATE = 24000
const FRAME_MS = 60
const SAMPLES_PER_FRAME = (SAMPLE_RATE * FRAME_MS) / 1000

export const wss = WebSocketServer ? new WebSocketServer({ noServer: true }) : null

// ---------------- 语音指令 → 电机 ----------------
// 只认明确的词，模型理解偏了也不会让她乱跑
let mcpSeq = 1
const MOVE_RULES = [
  { re: /停下|停住|别动|停止|站住|不用动|别走了|别跑了|停一?下/, direction: 'stop' },
  { re: /前进|前進|往前|往前去|向前|往前走|走过来|走近|朝前|朝前走|向前走/, direction: 'forward' },
  { re: /后退|後退|往后|往後|向后|向後|往回|退后|退後|退一步|往后退|往後退|倒车|倒車|倒退|退回去/, direction: 'backward' },
  { re: /左转|左轉|往左|向左|左拐|朝左|靠左|左移|往左边|左邊走|左边走/, direction: 'left' },
  { re: /右转|右轉|往右|向右|右拐|朝右|靠右|右移|往右边|右邊走|右边走/, direction: 'right' },
]
function parseMoveCmd(text) {
  const t = String(text || '')
  if (!t) return null
  for (const r of MOVE_RULES) if (r.re.test(t)) return { direction: r.direction }
  // 兜底：短句且带明确动作词（"退一点""走两步""左一点点"）。
  // 只带方向字、没有动作词的一律不理会 —— "左边有个杯子"不能让她动起来
  const s = t.replace(/[，。,.\s！!？?]/g, '')
  if (s.length <= 8) {
    if (/^(退|倒退|往回|往后|往後|往后退|退回去|退一?点|退一步)/.test(s)) return { direction: 'backward' }
    if (/^(停|站住|站好|别动|停下)/.test(s)) return { direction: 'stop' }
    if (/^左(转|走|移|拐|一?点)/.test(s)) return { direction: 'left' }
    if (/^右(转|走|移|拐|一?点)/.test(s)) return { direction: 'right' }
    if (/^(往前|前(进|走|移|一?点)|走(一?点|两步|吧))/.test(s)) return { direction: 'forward' }
  }
  return null
}

// ---------------- 语音指令 → 音量 ----------------
// 模型不知道设备有 self.audio_speaker.set_volume 这个工具，只会说"办不到"。
// 和电机一样，这边按关键词替她执行，模型只负责说话。
let curVolume = 50
// 中文数字 → 阿拉伯数字（"十五"→15、"二十"→20、"一百"→100）
const CN_NUM = { 零: 0, 一: 1, 二: 2, 两: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9 }
function toNum(s) {
  const str = String(s || '')
  if (/^\d+$/.test(str)) return Number(str)
  if (str === '一百' || str === '百') return 100
  const m = str.match(/^([一二两三四五六七八九])?十([一二三四五六七八九])?$/)
  if (m) return (m[1] ? CN_NUM[m[1]] : 1) * 10 + (m[2] ? CN_NUM[m[2]] : 0)
  if (str.length === 1 && CN_NUM[str] !== undefined) return CN_NUM[str]
  return NaN
}
const NUMTOK = '(\\d{1,3}|[零一二两三四五六七八九十百]{1,4})(?!点|下|会儿|会儿)'
const NOTNUM = '[^\\d零一二两三四五六七八九十百]{0,6}'
const VOLUME_RULES = [
  { re: /静音|别出声|不要出声|闭嘴/, type: 'abs', value: 0 },
  { re: /最大声|开到最大|最大音量|音量最大|调到最大/, type: 'abs', value: 100 },
  { re: new RegExp('(?:音量|声音)' + NOTNUM + NUMTOK), type: 'num' },
  { re: new RegExp(NUMTOK + NOTNUM + '(?:音量|声音)'), type: 'num' },
  { re: /太吵|太响|有点响|吵死|太大|太大声|小声|小一点|小点|轻一点|关小|调小|降低|低一点/, type: 'delta', value: -20 },
  { re: /听不清|听不见|听不到|太小|大声|大一点|大点|响一点|开大|调大|提高|高一点/, type: 'delta', value: 20 },
]
function parseVolumeCmd(text) {
  const t = String(text || '')
  if (!t) return null
  if (!/音量|声音|声儿|响度|大声|小声|静音|太响|太吵|听不清|听不见|听不到|大点|小点/.test(t)) return null
  for (const r of VOLUME_RULES) {
    const m = t.match(r.re)
    if (!m) continue
    if (r.type === 'num') {
      const v = toNum(m[1])
      if (Number.isFinite(v) && v >= 0 && v <= 100) return { volume: v }
      continue
    }
    if (r.type === 'abs') return { volume: r.value }
    if (r.type === 'delta') return { volume: Math.max(0, Math.min(100, curVolume + r.value)) }
  }
  return null
}

// ---------------- 立刻执行类命令（灯 / 屏幕主题 / 休眠） ----------------
// 识别到就直接做、直接播预合成句，不经过大模型
const FAST_CMDS = [
  { re: /开灯|打开灯|把灯打开|开个灯|灯打开|亮起来/, group: 'lampOn', mcp: ['self.lamp.turn_on', {}] },
  { re: /关灯|把灯关掉|灯关掉|关个灯|关了灯|灯关一下/, group: 'lampOff', mcp: ['self.lamp.turn_off', {}] },
  { re: /暗色|深色|黑暗模式|夜间模式|夜間模式/, group: 'dark', mcp: ['self.screen.set_theme', { theme: 'dark' }] },
  { re: /亮色|浅色|白天模式/, group: 'light', mcp: ['self.screen.set_theme', { theme: 'light' }] },
  { re: /休眠|睡吧|睡觉|睡一觉|退下|休息|安眠|不聊了|再见|拜拜|晚安/, group: 'sleep', sleep: true },
  { re: /指令模式|短句模式|动作模式|听指令|切换指令|变成指令/, group: 'cmdMode', mode: 'cmd' },
  { re: /对话模式|长句模式|聊天模式|退出指令|恢复正常/, group: 'talkMode', mode: 'talk' },
]
function parseFastCmd(text) {
  const t = String(text || '')
  if (!t) return null
  for (const r of FAST_CMDS) if (r.re.test(t)) return r
  return null
}

export function handleUpgrade(req, socket, head) {
  log('WS 升级请求:', req.url)
  if (!wss) { socket.destroy(); return false }
  if (!String(req.url || '').startsWith('/xiaozhi/v1')) { log('不是设备连的路径，忽略'); return false }
  wss.handleUpgrade(req, socket, head, (ws) => wss.emit('connection', ws, req))
  return true
}

if (wss) wss.on('connection', (ws, req) => {
  log('设备连上', req.socket.remoteAddress)
  setOnline(true, String(req.socket.remoteAddress || '').replace('::ffff:', ''))
  let decoder = null, encoder = null
  try {
    if (OpusScript) {
      decoder = new OpusScript(SAMPLE_RATE, 1, OpusScript.Application.AUDIO)
      encoder = new OpusScript(SAMPLE_RATE, 1, OpusScript.Application.AUDIO)
    }
  } catch (e) { log('Opus 初始化失败', e.message) }

  let sessionId = 's' + Date.now().toString(36)
  let protoVer = 1
  let listening = false
  let chunks = []
  let energyFrames = 0
  let quietMs = 0
  let peakRms = 0
  let firstHit = -1      // 第一帧超过门限的位置（用于裁掉开头噪声）
  let lastHit = -1       // 最后一帧超过门限的位置（用于裁掉结尾噪声）
  let busy = false
  let turnAbort = null   // 当前这一轮的取消器：设备一中断，立刻掐掉在飞的识别/回话
  let muteUntil = 0   // 命令执行后的静默期：这段时间内丢弃麦克风音频，防止她自己说话/宿舍噪音触发新一轮
  let dbg = 0
  const rmsHist = []
  const sendJson = (o) => { try { ws.send(JSON.stringify(o)) } catch {} }
    // 顶部 HUD 状态文字（极短字符串，不参与语音）
    const setStatus = (v) => sendJson({ session_id: sessionId, type: 'status', value: v })
  const reset = () => { chunks = []; energyFrames = 0; quietMs = 0; peakRms = 0; firstHit = -1; lastHit = -1 }

  function stripBinfmt(buf) {
    // 协议 v2/v3 可能带 16 字节头
    if (buf.length > 16) {
      const ver = buf.readUInt16LE(0)
      if (ver === 2 || ver === 3) {
        const type = ver === 2 ? buf.readUInt16LE(2) : buf.readUInt8(0)
        const psize = ver === 2 ? buf.readUInt32LE(12) : buf.readUInt16LE(2)
        if (psize > 0 && psize <= buf.length - 16) return buf.slice(buf.length - psize)
      }
    }
    return buf
  }

  async function finish() {
    if (busy) return
    // 只把真正说话那一段送去识别：短命令夹在 10 秒噪声里，识别会瞎猜
    let pcm = Buffer.concat(chunks)
    if (firstHit >= 0 && lastHit > firstHit) {
      const from = Math.max(0, firstHit - 3)
      const to = Math.min(chunks.length, lastHit + 12)
      const trimmed = Buffer.concat(chunks.slice(from, to))
      if (trimmed.length >= SAMPLE_RATE * 2 * 0.3) {
        pcm = trimmed
        log('裁静音', chunks.length, '帧 →', to - from, '帧')
      }
    }
    reset()
    if (pcm.length < SAMPLE_RATE * 2 * 0.4) { log('太短，忽略'); return }
    busy = true; listening = false; state.busy = true
    const t0 = Date.now()
    log('识别中…', (pcm.length / 32000).toFixed(1), 's')
    // 立刻放垫场句，别让人干等。异步播放：垫场期间识别照跑，不占关键路径
    let fillerStarted = false
    let fillerDoneAt = 0
    if (FILLER_PACKETS.length) {
      try {
        sendJson({ session_id: sessionId, type: 'tts', state: 'start' })
        fillerStarted = true
        fillerSeq = (fillerSeq + 1) % FILLER_PACKETS.length   // 轮着用，免得每次都同一句像卡碟
        const pk = FILLER_PACKETS[fillerSeq]
        fillerDoneAt = Date.now() + pk.length * 55
        muteUntil = Math.max(muteUntil, fillerDoneAt + 500)   // 垫场自己的声音也别被录回来
        ;(async () => {
          try {
            for (const one of pk) { ws.send(one); await new Promise((r) => setTimeout(r, 55)) }
          } catch {}
        })()
      } catch (e) { log('垫场句播放失败', e.message) }
    }
    const fired = new Set()
    const sendMcp = (name, args) => {
      try {
        const id = mcpSeq++
        sendJson({ type: 'mcp', payload: { jsonrpc: '2.0', id, method: 'tools/call', params: { name, arguments: args || {} } } })
        fired.add(String(name))
        return true
      } catch (e) { log('MCP 发送失败', e.message); return false }
    }
    // 听清就先动，不陪她等语音合成。返回 { group, sleep } 或 null
    // 任何命令一旦命中，都立刻锁麦 —— 统一在这里设，不留空档
    const lockMic = (ms = 2500) => { muteUntil = Math.max(muteUntil, Date.now() + ms) }
    const actOn = (heard) => {
      try {
        const mv = parseMoveCmd(heard)
        if (mv) {
          const isStop = mv.direction === 'stop'
          sendMcp('self.motor.move', { direction: mv.direction, speed: isStop ? 0 : 85, seconds: isStop ? 1 : 3 })
          setStatus('Run: ' + (isStop ? 'Stop' : mv.direction.charAt(0).toUpperCase() + mv.direction.slice(1)))
          lockMic()
          log('电机 ←', mv.direction, '| 已锁麦 |', String(heard).slice(0, 16))
          return { group: REPLY_KEYS[mv.direction] || null }
        }
      } catch (e) { log('电机指令失败:', e.message) }
      try {
        const vol = parseVolumeCmd(heard)
        if (vol) {
          sendMcp('self.audio_speaker.set_volume', { volume: vol.volume })
          curVolume = vol.volume
          lockMic()
          log('音量 ←', vol.volume, '| 已锁麦 |', String(heard).slice(0, 16))
          return { group: 'vol' }
        }
      } catch (e) { log('音量指令失败:', e.message) }
      try {
        const f = parseFastCmd(heard)
        if (f) {
          if (f.mcp) sendMcp(f.mcp[0], f.mcp[1])
          if (f.mode) { recMode = f.mode; recModeAt = Date.now(); log('切换录音模式 →', f.mode === 'cmd' ? '指令模式' : '对话模式') }
          lockMic()
          log('快命令 ←', f.group, '| 已锁麦 |', String(heard).slice(0, 16))
          return { group: f.group, sleep: !!f.sleep }
        }
      } catch (e) { log('快命令失败:', e.message) }
      return null
    }

    try {
      const wavBuf = pcmToWav(pcm)
      try { fs.writeFileSync('D:\\\\Aurabot\\\\work\\\\esp32\\\\audio\\\\last-in.wav', wavBuf) } catch {}
      let heard = ''
      let r = null
      let cannedPk = null
      let cmdSleep = false
      const ac = new AbortController()
      turnAbort = ac

      // 第一步：只识别。听到「前进」就立刻让轮子动，不用等她想完、说完
      try {
        const a = await askAsr(wavBuf, ac.signal)
        if (a && a.ok && a.heard) {
          heard = String(a.heard)
          sendJson({ session_id: sessionId, type: 'stt', text: heard }); setStatus('Thinking')
          log('先听清', heard.slice(0, 20), '(' + (Date.now() - t0) + 'ms)')
          const cmd = actOn(heard)
          const pk = cmd && cmd.group ? pickReplyCmd(cmd.group) : null
          if (pk) {
            // 命令类：动作已经做了，用预合成句直接回，不调大模型，省掉 5～12 秒思考
            cannedPk = pk
            cmdSleep = !!(cmd && cmd.sleep)
            r = { ok: true, spoken: '', voiceFile: null, fastReply: true }
            log('快回复（预合成）', cmd.group)
          } else {
            // 大模型 + 云端 TTS 现在要 14～40 秒。超过 2.5 秒还没回来就先出声，
            // 别让人对着空气干等；真回复到了再接着播。
            let thinkDone = false
            const thinkTimer = setTimeout(() => {
              if (thinkDone) return
              const pk = pickReplyCmd('thinking')
              if (!pk) return
              try {
                if (!fillerStarted) { sendJson({ session_id: sessionId, type: 'tts', state: 'start' }); fillerStarted = true }
              } catch {}
              fillerDoneAt = Math.max(fillerDoneAt, Date.now() + pk.length * 55 + 200)
              log('先出声（合成还在路上）')
              ;(async () => {
                try {
                  for (const one of pk) { ws.send(one); await new Promise((r2) => setTimeout(r2, 55)) }
                } catch {}
              })()
            }, 2500)
            try {
              r = await askChat(heard, ac.signal)
            } finally {
              thinkDone = true
              clearTimeout(thinkTimer)
            }
            log('她想完', (Date.now() - t0) + 'ms')
          }
        } else {
          log('先识别没结果，走一体流程', a && a.error)
        }
      } catch (e) { log('回话失败，改走一体流程', e.message) }

      // 兜底：一体流程（识别 + 回话一次完成）
      if (!r) {
        // 指令模式下识别整体失败：也不要去跑 180 秒的一体流程，直接说没听清
        if (recMode === 'cmd') {
          const p = pickReplyCmd('pardon')
          if (p) { cannedPk = p; r = { ok: true, spoken: '', voiceFile: null, fastReply: true }; log('指令模式识别失败 → 直接回"没听清"') }
        }
      }
      if (!r) {
        r = await askDsh(wavBuf)
        if (r && r.ok && r.heard) {
          heard = String(r.heard)
          sendJson({ session_id: sessionId, type: 'stt', text: heard }); setStatus('Thinking')
          actOn(heard)
        }
      }
      if (!r || !r.ok) { log('上游失败', r && (r.error || r.stage)); sendJson({ session_id: sessionId, type: 'tts', state: 'stop' }); return }

      // 她自己决定要操作的设备调用（关键词刚才已经发过的就不再发）
      try {
        const calls = Array.isArray(r.toolCalls) ? r.toolCalls : []
        for (const c of calls) {
          if (!c || !c.name) continue
          if (fired.has(String(c.name))) continue
          sendMcp(String(c.name), c.arguments || {})
          log('设备调用 ←', c.name, JSON.stringify(c.arguments || {}).slice(0, 60))
        }
      } catch (e) { log('设备调用失败:', e.message) }
      const C2 = loadCfg()
      const words = (C2.sleepWords || []).map((w) => String(w).trim()).filter(Boolean)
      const sleepWords = new RegExp(words.length ? words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') : '休眠')
      const wantSleep = sleepWords.test(heard)
      const reply = String(r.spoken || r.reply || '')
      // ===== 情绪 → 屏幕动态表情（只影响脸上的动画，不参与人格和说话内容）=====
      const EMO_RULES = [
        ['crying', ['呜呜', '想哭', '哭死', '掉眼泪']],
        ['laughing', ['哈哈', '嘿嘿', '嘻嘻', '笑死', '好笑', '噗嗤']],
        ['loving', ['喜欢', '爱你', '抱抱', '想你', '心疼', '宝贝']],
        ['kissy', ['亲亲', '么么', '啵']],
        ['angry', ['生气', '哼', '讨厌', '不理你', '烦人']],
        ['sad', ['难过', '委屈', '失落', '不开心', '伤心']],
        ['embarrassed', ['不好意思', '害羞', '脸红', '别说了']],
        ['shocked', ['天啊', '居然', '竟然', '没想到', '吓']],
        ['sleepy', ['困了', '睡了', '晚安', '累了']],
        ['delicious', ['好吃', '真香', '馋', '流口水']],
        ['confident', ['包在我', '没问题', '厉害吧', '放心']],
        ['silly', ['略略', '调皮', '卖萌', '傻']],
        ['winking', ['你懂的', '眨个眼']],
        ['cool', ['稳了', '专业', '酷']],
        ['thinking', ['让我想想', '嗯…', '嗯...', '我想想', '不确定', '也许']],
        ['surprised', ['真的吗', '哎呀', '居然呀', '！']],
        ['confused', ['不懂', '什么意思', '啊？', '？']],
        ['relaxed', ['舒服', '放松', '随便', '慢慢来']],
        ['happy', ['开心', '高兴', '好呀', '太好', '真棒']],
      ]
      const pickEmotion = (t) => {
        const s = String(t || '')
        for (const [name, keys] of EMO_RULES) {
          for (const k of keys) if (s.includes(k)) return name
        }
        return 'neutral'
      }
      setStatus('Speaking')
      sendJson({ session_id: sessionId, type: 'llm', emotion: pickEmotion(reply) })
      if (reply) sendJson({ session_id: sessionId, type: 'tts', state: 'sentence_start', text: reply })
      if (!fillerStarted) sendJson({ session_id: sessionId, type: 'tts', state: 'start' })
      if (r.voiceFile) {
        const packets = await mp3ToOpusPackets(r.voiceFile)
        // 回话期间不收音：否则她自己的声音会被录进去，当成主人说的新一句
        muteUntil = Math.max(muteUntil, Date.now() + packets.length * 55 + 1500)
        // 垫场还没播完就先等它播完，别让两段声音叠在一起
        const rest = fillerDoneAt - Date.now()
        if (rest > 0) await new Promise((r2) => setTimeout(r2, rest))
        log('TTS 包数', packets.length)
        for (const pk of packets) {
          if (pk && pk.length) ws.send(pk)
          await new Promise((r2) => setTimeout(r2, 55))
        }
      } else if (cannedPk) {
        // 预合成快回复：整段 0 毫秒就绪，只等垫场播完
        muteUntil = Math.max(muteUntil, Date.now() + cannedPk.length * 55 + 1500)
        const rest = fillerDoneAt - Date.now()
        if (rest > 0) await new Promise((r2) => setTimeout(r2, rest))
        log('快回复包数', cannedPk.length)
        for (const one of cannedPk) { ws.send(one); await new Promise((r2) => setTimeout(r2, 55)) }
      }
      sendJson({ session_id: sessionId, type: 'tts', state: 'stop' })
      setStatus('Listening')
      log('已回复：', reply.slice(0, 30))
      try {
        recordTurn({
          at: Date.now(), heard, reply: (cannedPk ? '（预合成快回复）' : reply).slice(0, 200),
          asrMs: Number(r.tAsr || 0) + Number(r.tConv || 0), totalMs: Date.now() - t0, sleep: wantSleep,
        })
      } catch {}
      if (wantSleep || cmdSleep) { log('收到休眠指令，结束会话'); listening = false; setTimeout(() => { try { ws.close() } catch {} }, 1200) }
    } catch (e) {
      log('处理失败：', e.message)
      sendJson({ session_id: sessionId, type: 'tts', state: 'stop' })
    } finally { busy = false; state.busy = false; turnAbort = null }
  }

  ws.on('message', (data, isBinary) => {
    if (!isBinary) {
      let m = null
      try { m = JSON.parse(data.toString()) } catch { return }
      if (m.type === 'hello') {
        sessionId = m.session_id || sessionId
        protoVer = Number(m.version || 1) || 1
        sendJson({ type: 'hello', transport: 'websocket', session_id: sessionId,
          audio_params: { format: 'opus', sample_rate: OUT_RATE, channels: 1, frame_duration: FRAME_MS } })
        log('握手完成')
      } else if (m.type === 'listen') {
        if (m.state === 'start' || m.state === 'detect') {
          listening = true; reset()
          log('开始收音', recMode === 'cmd' ? '（指令模式 2.5 秒）' : '（对话模式）')
        }
        else if (m.state === 'stop') { log('设备报说完了'); if (energyFrames > 3 && chunks.length > 6) finish(); else listening = false }
      } else if (m.type === 'abort') {
        listening = false; reset()
        try { if (turnAbort) turnAbort.abort() } catch {}
        log('设备中断，已取消在飞的请求')
      }
      else if (m.type === 'mcp') {
        const p = m.payload || {}
        if (p.error) log('MCP 错误:', JSON.stringify(p.error).slice(0, 80))
        else log('MCP ok:', String(p.result || '').slice(0, 60))
      }
      return
    }
    if (!listening || !decoder || busy) return
    if (Date.now() < muteUntil) return   // 静默期内直接丢弃
    try {
      const rawFrame = protoVer > 1 ? stripBinfmt(Buffer.from(data)) : Buffer.from(data)
      const pcm = decoder.decode(rawFrame)
      let buf = pcm instanceof Uint8Array ? Buffer.from(pcm) : Buffer.from(new Uint8Array(pcm.buffer || pcm))
      // opusscript 的解码缓冲可能比实际帧大，按 60ms 截断
      const want = SAMPLES_PER_FRAME * 2
      if (buf.length > want) buf = buf.subarray(0, want)
      chunks.push(buf)
      // 硬上限：不管 VAD 怎么判，超过 10 秒必须收尾，绝不能再录 45 秒噪音
      // 硬上限：指令模式固定窗口；对话模式也别等 10 秒，噪声下 VAD 收不了尾
      if (recMode === 'cmd') {
        if (chunks.length * FRAME_MS >= CMD_WINDOW_MS) { log('指令模式到窗口上限，收尾'); finish(); return }
      } else if (chunks.length * FRAME_MS > 5000) { log('收音超 5 秒，强制收尾'); finish(); return }
      let sum = 0
      const n = Math.floor(buf.length / 2)
      for (let i = 0; i < n; i++) { const v = buf.readInt16LE(i * 2); sum += v * v }
      const rms = Math.sqrt(sum / Math.max(1, n))
      const C = loadCfg()
      rmsHist.push(rms); if (rmsHist.length > 40) rmsHist.shift()
      const sorted = [...rmsHist].sort((a, b) => a - b)
      const floor = sorted[Math.floor(sorted.length * 0.25)] || 0
      const th = Math.max(Number(C.vadMinThreshold) || 900, floor * (Number(C.vadFloorMul) || 1.5))
      if (dbg < 4) { console.log('[xz] 帧 rms', Math.round(rms), '底噪', Math.round(floor), '峰值', Math.round(peakRms), '阈值', Math.round(th)); dbg++ }
      if (rms > peakRms) peakRms = rms
      else peakRms = peakRms * 0.98   // 峰值缓慢回落，一次爆音不会把门限顶死
      if (rms > th) {
        quietMs = 0; energyFrames++
        if (firstHit < 0) firstHit = chunks.length - 1
        lastHit = chunks.length - 1
      } else { quietMs += FRAME_MS }
      const silMs = recMode === 'cmd' ? CMD_SILENCE_MS : (Number(C.silenceMs) || 1200)
      if (quietMs >= silMs && energyFrames >= (Number(C.minSpeechFrames) || 8)) finish()
    } catch { /* 忽略坏帧 */ }
  })
  ws.on('close', () => { log('设备断开'); setOnline(false) })
  ws.on('error', (e) => log('ws 错误', e.message))
})

// 模块被引入时也预热垫场句
buildFillers().catch(() => {})
buildReplies().catch(() => {})

// ASR 预热：机器空闲一段时间后第一次推理要 9～22 秒，先拿一段静音跑一次把模型叫醒
async function warmAsr() {
  try {
    const pcm = Buffer.alloc(Math.floor(SAMPLE_RATE * 2 * 0.6))
    const wav = pcmToWav(pcm)
    const url = RELAY + '/asr' + (TOKEN ? '?token=' + encodeURIComponent(TOKEN) : '')
    const t = Date.now()
    await fetch(url, { method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ audio: wav.toString('base64') }), signal: AbortSignal.timeout(120000) })
    console.log('[xz] ASR 预热完成', Date.now() - t, 'ms')
  } catch (e) { console.log('[xz] ASR 预热失败', e.message) }
}
warmAsr()

// ---------------- 独立运行模式 ----------------
if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  const server = http.createServer((req, res) => {
    const u = new URL(req.url, 'http://localhost')
    if (u.pathname.startsWith('/xiaozhi/ota')) {
      const body = JSON.stringify(otaPayload(WS_PORT))
      res.writeHead(200, { 'content-type': 'application/json; charset=utf-8' })
      return res.end(body)
    }
    res.writeHead(404); res.end('not found')
  })
  server.on('upgrade', (req, socket, head) => { handleUpgrade(req, socket, head) })
  buildFillers()
server.listen(WS_PORT, '0.0.0.0', () => {
    log('独立模式启动  OTA http://' + IP + ':' + WS_PORT + '/xiaozhi/ota/  WS ws://' + IP + ':' + WS_PORT + '/xiaozhi/v1/')
    log('依赖 ws=' + !!WebSocketServer + ' opus=' + !!OpusScript)
  })
}
