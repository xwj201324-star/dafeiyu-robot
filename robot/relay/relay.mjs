// 局域网中继（阶段 0）
// 原因：DSH 只监听 127.0.0.1，手机和 ESP32 连不进来。这个小服务监听 0.0.0.0，把请求转发给 DSH。
// 用法：node relay.mjs   （或者 run-relay.cmd 双击）
// 依赖：Node 18+ 自带的 http / fetch，不装任何包。

import http from 'node:http'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { execFile } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { otaPayload, handleUpgrade, wss } from './xiaozhi-server.mjs'
import { handleHttp as xzHttp, touch } from './xiaozhi-panel.mjs'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const PORT = Number(process.env.RELAY_PORT || 8765)
function readToken() {
  try {
    return fs.readFileSync(path.join(HERE, 'relay-token.txt'), 'utf8').trim()
  } catch { return '' }
}
// 口令：环境变量优先，其次同目录 relay-token.txt；都为空则不校验
const TOKEN = String(process.env.RELAY_TOKEN || readToken() || '').trim()
const PORT_FILE = path.join(HERE, 'dsh-port.txt')
const PORTS_FILE = path.join(HERE, 'dsh-ports.txt')

function readDshPorts() {
  const list = []
  try {
    const t = fs.readFileSync(PORT_FILE, 'utf8').trim()
    if (/^\d+$/.test(t)) list.push(t)
  } catch { /* ignore */ }
  try {
    for (const line of fs.readFileSync(PORTS_FILE, 'utf8').split(/\r?\n/)) {
      const s = line.trim()
      if (/^\d+$/.test(s) && !list.includes(s)) list.push(s)
    }
  } catch { /* ignore */ }
  if (!list.length) list.push('63754')
  return list
}

function execP(cmd, args) {
  return new Promise((resolve, reject) => {
    execFile(cmd, args, { maxBuffer: 16 * 1024 * 1024 }, (err, out) => (err ? reject(err) : resolve(out)))
  })
}

/** 本机 127.0.0.1 上监听的端口，带 PID（DSH 换了端口也能找回来） */
async function scanListeningPorts() {
  try {
    const stdout = await execP('netstat', ['-ano'])
    const list = []
    for (const line of stdout.split(/\r?\n/)) {
      const m = line.match(/TCP\s+127\.0\.0\.1:(\d+)\s+\S+\s+LISTENING\s+(\d+)/i)
      if (m) list.push({ port: m[1], pid: m[2] })
    }
    return list
  } catch { return [] }
}

/** DSH 主进程的 PID（进程名里带 DeepSeek Harness，Electron 会有多个） */
async function dshPids() {
  try {
    const stdout = await execP('tasklist', ['/FO', 'CSV', '/NH'])
    const pids = new Set()
    for (const line of stdout.split(/\r?\n/)) {
      const m = line.match(/^"([^"]+)","(\d+)"/)
      if (m && /DeepSeek Harness/i.test(m[1])) pids.add(m[2])
    }
    return pids
  } catch { return new Set() }
}

// 判据：必须是 DSH 自己的接口，而且要验内容。
// 只看「200 + JSON 类型」不够 —— 实测 QQ 在 9210 上对任意路径都回 200 + JSON，
// 会把探测带偏，中继于是把所有语音请求全发给了 QQ。
async function probe(base) {
  try {
    const r = await fetch(base + '/aurabot/api/modules', { signal: AbortSignal.timeout(1500) })
    if (!r.ok) return false
    if (!String(r.headers.get('content-type') || '').includes('json')) return false
    const obj = await r.json()
    return !!(obj && obj.ok === true && Array.isArray(obj.list))
  } catch { return false }
}

/** DSH 端口每次重启都会变：按进程 PID 找它监听的端口，再用 /aurabot/api/modules 验明正身 */
async function detectDshBase() {
  if (process.env.DSH_URL) return String(process.env.DSH_URL).replace(/\/+$/, '')
  const known = readDshPorts()

  // 1) 缓存里记过的端口先试（最快）
  for (const p of known) {
    if (await probe(`http://127.0.0.1:${p}`)) return `http://127.0.0.1:${p}`
  }

  const [pids, listening] = await Promise.all([dshPids(), scanListeningPorts()])
  const candidates = []
  const push = (p) => { if (p && !candidates.includes(p)) candidates.push(p) }

  // 2) DSH 进程自己监听的端口（最可靠）
  for (const x of listening) if (pids.has(x.pid)) push(x.port)
  // 3) 还是没找到，就把本机所有监听端口都试一遍
  if (!candidates.length) {
    for (const x of listening) if (Number(x.port) >= 1024) push(x.port)
  }

  for (const p of candidates) {
    const base = `http://127.0.0.1:${p}`
    if (await probe(base)) return base
  }
  return `http://127.0.0.1:${known[0]}`
}

const DSH = String(process.env.DSH_URL || `http://127.0.0.1:${readDshPorts()[0]}`).replace(/\/+$/, '')
const API = DSH + '/aurabot/api/ext/robot'
const AB = path.join(process.env.USERPROFILE || '', '.dsh', 'plugins-data', 'aurabot')
// 她的语音可能落在两个地方，都认
const VOICE_DIRS = process.env.VOICE_DIR
  ? [process.env.VOICE_DIR]
  : [path.join(AB, 'voice-cache'), path.join(AB, 'modules-data', 'tts-api', 'out'), path.join(AB, 'modules-data', 'tts-api', 'voices'), path.join(AB, 'modules-data', 'robot', 'filler')]

function findAudio(name) {
  for (const dir of VOICE_DIRS) {
    const file = path.join(dir, name)
    if (fs.existsSync(file)) return file
  }
  return null
}
const MAX_BODY = 8 * 1024 * 1024 // 8MB，阶段 0.5 上传录音也够

const json = (res, code, obj) => {
  const s = JSON.stringify(obj)
  res.writeHead(code, { 'content-type': 'application/json; charset=utf-8', 'content-length': Buffer.byteLength(s) })
  res.end(s)
}

const readBody = (req) => new Promise((resolve, reject) => {
  const chunks = []
  let size = 0
  req.on('data', (c) => {
    size += c.length
    if (size > MAX_BODY) { reject(new Error('too large')); req.destroy(); return }
    chunks.push(c)
  })
  req.on('end', () => {
    const raw = Buffer.concat(chunks).toString('utf8')
    try { resolve(raw ? JSON.parse(raw) : {}) } catch { resolve({}) }
  })
  req.on('error', reject)
})

let API_BASE = null
async function apiBase() {
  if (!API_BASE) API_BASE = (await detectDshBase()) + '/aurabot/api/ext/robot'
  return API_BASE
}

async function upstream(pathname, body) {
  const build = async () => {
    const url = (await apiBase()) + pathname
    const opt = body === undefined
      ? { signal: AbortSignal.timeout(180000) }
      : {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(body),
          signal: AbortSignal.timeout(180000),
        }
    return { url, opt }
  }
  try {
    const { url, opt } = await build()
    const r = await fetch(url, opt)
    const text = await r.text()
    try { return JSON.parse(text) } catch { return { ok: false, error: '上游不是 JSON: ' + text.slice(0, 200) } }
  } catch (err) {
    // DSH 可能重启换了端口：清掉缓存，重新探测后再试一次
    API_BASE = null
    const { url, opt } = await build()
    const r = await fetch(url, opt)
    const text = await r.text()
    try { return JSON.parse(text) } catch { return { ok: false, error: '上游不是 JSON: ' + text.slice(0, 200) } }
  }
}

const server = http.createServer(async (req, res) => {
  const u = new URL(req.url, 'http://localhost')
  const p = u.pathname.replace(/\/+$/, '') || '/'
  try {
    // 口令（配置了就校验；首页和音频不校验，控制类接口必须带）
    if (TOKEN && p !== '/' && p !== '/index.html' && p !== '/audio' && !p.startsWith('/xiaozhi/')) {
      const given = u.searchParams.get('token') || req.headers['x-relay-token'] || ''
      if (String(given) !== TOKEN) return json(res, 401, { ok: false, error: 'relay 口令不对' })
    }

    if (p === '/' || p === '/index.html') {
      const html = fs.readFileSync(path.join(HERE, 'test.html'))
      res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' })
      return res.end(html)
    }

    if (p === '/ping') return json(res, 200, await upstream('/'))

    // OpenAI 兼容接口（给 xiaozhi 社区服务端当大模型用）
    if (p === '/v1/models' || p === '/v1/chat/completions') {
      if (req.method === 'POST') {
        const body = await readBody(req)
        return json(res, 200, await upstream(p, body))
      }
      return json(res, 200, await upstream(p))
    }

    // 垫场句：一句"嗯…"，客户端先播着不冷场
    if (p === '/filler') return json(res, 200, await upstream('/filler'))

    // A/B 试听：原样转发给模块的 /voice-ab
    if (p === '/voice-ab') {
      const qs = u.searchParams.toString()
      return json(res, 200, await upstream('/voice-ab' + (qs ? '?' + qs : '')))
    }

    if (p === '/say' && req.method === 'GET') {
      // 原样转发所有参数（text / sample / token 都要带上）
      return json(res, 200, await upstream('/say?' + u.searchParams.toString()))
    }

    if (p === '/chat' && req.method === 'POST') {
      const body = await readBody(req)
      if (!body.text) return json(res, 400, { ok: false, error: '缺少 text' })
      return json(res, 200, await upstream('/chat', body))
    }

    // 只识别，不调模型
    if (p === '/asr' && req.method === 'POST') {
      const body = await readBody(req)
      if (!body.audio) return json(res, 400, { ok: false, error: '缺少 audio' })
      return json(res, 200, await upstream('/asr', body))
    }

    // 阶段 0.5：录音上传
    if (p === '/listen' && req.method === 'POST') {
      const body = await readBody(req)
      if (!body.audio) return json(res, 400, { ok: false, error: '缺少 audio' })
      return json(res, 200, await upstream('/listen', body))
    }

    // 播放她的语音：?f=文件名（只允许单层文件名，只在已知目录里找）
    if (p === '/audio') {
      const name = u.searchParams.get('f') || ''
      if (!/^[A-Za-z0-9._-]+$/.test(name)) return json(res, 400, { ok: false, error: '文件名不合法' })
      const file = findAudio(name)
      if (!file) return json(res, 404, { ok: false, error: '没有这个音频', name, dirs: VOICE_DIRS })
      const buf = fs.readFileSync(file)
      const ext = path.extname(name).toLowerCase()
      const type = ext === '.mp3' ? 'audio/mpeg' : ext === '.wav' ? 'audio/wav' : ext === '.ogg' ? 'audio/ogg' : 'application/octet-stream'
      res.writeHead(200, { 'content-type': type, 'content-length': buf.length, 'accept-ranges': 'none' })
      return res.end(buf)
    }

    if (p === '/audio-list') {
      const out = {}
      for (const dir of VOICE_DIRS) {
        out[dir] = fs.existsSync(dir) ? fs.readdirSync(dir).filter((f) => /\.(mp3|wav|ogg)$/i.test(f)).slice(-5) : []
      }
      return json(res, 200, { ok: true, dirs: out })
    }

    // 测试入口：直接让已连接的设备执行一条电机指令，不用说话。
    // 只在本机/局域网内、且要带 token 才能用。
    if (p.startsWith('/xiaozhi/cmd')) {
      if (TOKEN && u.searchParams.get('token') !== TOKEN) {
        return json(res, 401, { ok: false, error: '缺 token' })
      }
      const dir = String(u.searchParams.get('direction') || 'forward')
      const speed = Math.max(1, Math.min(100, Number(u.searchParams.get('speed') || 50)))
      const secs = Math.max(1, Math.min(10, Number(u.searchParams.get('seconds') || 2)))
      const allow = ['forward', 'backward', 'left', 'right', 'stop']
      const tool = String(u.searchParams.get('tool') || '')
      const clients = wss ? [...wss.clients] : []
      if (!clients.length) return json(res, 503, { ok: false, error: '设备没连上' })
      const id = Math.floor(Date.now() / 1000) % 2000000
      let msg
      if (tool) {
        // 通用入口：?tool=self.lamp.turn_on&args={"x":1}
        let args = {}
        try { args = JSON.parse(String(u.searchParams.get('args') || '{}')) } catch { /* 空参数 */ }
        msg = {
          type: 'mcp',
          payload: { jsonrpc: '2.0', id, method: 'tools/call', params: { name: tool, arguments: args } },
        }
        try { (clients.forEach((c) => { try { c.send(JSON.stringify(msg)) } catch (e) { /* 跳过死连接 */ } })) } catch (e) {
          return json(res, 500, { ok: false, error: e.message })
        }
        console.log('[relay] 工具指令 →', tool, JSON.stringify(args), '（设备数', clients.length, '）')
        return json(res, 200, { ok: true, tool, args, devices: clients.length, id })
      }
      if (!allow.includes(dir)) {
        return json(res, 400, { ok: false, error: 'direction 只能是 ' + allow.join(' / ') })
      }
      msg = {
        type: 'mcp',
        payload: {
          jsonrpc: '2.0', id, method: 'tools/call',
          params: { name: 'self.motor.move', arguments: { direction: dir, speed: speed, seconds: secs } },
        },
      }
      try { (clients.forEach((c) => { try { c.send(JSON.stringify(msg)) } catch (e) { /* 跳过死连接 */ } })) } catch (e) {
        return json(res, 500, { ok: false, error: e.message })
      }
      console.log('[relay] 测试指令 →', dir, '（设备数', clients.length, '）')
      return json(res, 200, { ok: true, sent: dir, devices: clients.length, id })
    }

    if (p.startsWith('/xiaozhi/')) {
      if (xzHttp(req, res, u)) return
      if (p.startsWith('/xiaozhi/ota')) {
        touch()
        const payload = otaPayload(PORT)
        console.log('[relay] OTA 请求 → 回给设备的地址:', payload.websocket.url)
        return json(res, 200, payload)
      }
    }

    return json(res, 404, { ok: false, error: '没有这个接口', path: p })
  } catch (err) {
    const msg = err && err.message ? err.message : String(err)
    console.error('[relay]', p, msg)
    return json(res, 500, { ok: false, error: msg })
  }
})

// 端口被占（开机自启时可能已经有一个在跑）→ 直接安静退出，不报错刷屏
server.on('connection', (s) => {
  console.log('[relay] TCP 接入', s.remoteAddress + ':' + s.remotePort)
  s.on('close', () => console.log('[relay] TCP 关闭', s.remoteAddress + ':' + s.remotePort))
})
server.on('upgrade', (req, socket, head) => {
  if (!handleUpgrade(req, socket, head)) { try { socket.destroy() } catch {} }
})

server.on('error', (err) => {
  if (err && err.code === 'EADDRINUSE') {
    console.log('端口 ' + PORT + ' 已经在用了（应该已经有一个中继在跑），这次不重复启动。')
    process.exit(0)
  }
  console.error('[relay] 启动失败：', err && err.message)
  process.exit(1)
})

server.listen(PORT, '0.0.0.0', () => {
  console.log('中继起来了：')
  console.log('  本机测试  http://127.0.0.1:' + PORT + '/')
  for (const [name, list] of Object.entries(os.networkInterfaces())) {
    for (const n of list || []) {
      if ((n.family === 'IPv4' || n.family === 4) && !n.internal) {
        console.log('  手机打开  http://' + n.address + ':' + PORT + '/' + (TOKEN ? '?token=' + TOKEN : '') + '   (' + name + ')')
      }
    }
  }
  apiBase().then((b) => console.log('  上游      ' + b + (API_BASE ? '' : '（没找到能连的 DSH 端口）'))).catch(() => {})
  console.log('  语音目录  ' + VOICE_DIRS.join('  |  '))
  if (TOKEN) console.log('  口令      已开启')
})
