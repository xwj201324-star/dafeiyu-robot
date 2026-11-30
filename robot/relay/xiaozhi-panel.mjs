// 本地小智「控制台」：状态 + 可调参数（挂在 8765 上）
import fs from 'node:fs'

const CFG_PATH = 'D:\\Aurabot\\work\\esp32\\xiaozhi-config.json'

export const DEFAULT_CFG = {
  silenceMs: 900,
  minSpeechFrames: 8,
  vadFloorMul: 2.2,
  vadMinThreshold: 900,
  sleepWords: ['休眠', '睡觉', '睡吧', '退下', '休息吧', '不聊了', '再见'],
  continueChat: true,
  ttsSampleRate: 24000,
  ttsBitrate: '32k',
  maxTurns: 50,
  otaUrl: '',
}

export function loadCfg() {
  try {
    const c = JSON.parse(fs.readFileSync(CFG_PATH, 'utf8'))
    return { ...DEFAULT_CFG, ...c }
  } catch {
    return { ...DEFAULT_CFG }
  }
}

export function saveCfg(patch) {
  const next = { ...loadCfg(), ...patch }
  fs.mkdirSync('D:\\Aurabot\\work\\esp32', { recursive: true })
  fs.writeFileSync(CFG_PATH, JSON.stringify(next, null, 2), 'utf8')
  return next
}

export const state = {
  online: false,
  deviceIp: '',
  connectedAt: 0,
  lastSeen: 0,
  busy: false,
  turns: [],
  stats: { turns: 0, asrTotalMs: 0, replyTotalMs: 0 },
}

export function setOnline(on, ip) {
  state.online = !!on
  if (ip) state.deviceIp = ip
  state.lastSeen = Date.now()
  if (on) state.connectedAt = Date.now()
}

export function touch(ip) {
  state.lastSeen = Date.now()
  if (ip) state.deviceIp = ip
}

export function recordTurn(t) {
  state.turns.unshift(t)
  const cfg = loadCfg()
  while (state.turns.length > cfg.maxTurns) state.turns.pop()
  state.stats.turns += 1
  if (t.asrMs) state.stats.asrTotalMs += t.asrMs
  if (t.totalMs) state.stats.replyTotalMs += t.totalMs
  state.lastSeen = Date.now()
}

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]))
}

export function statusJson() {
  const cfg = loadCfg()
  return {
    ok: true,
    now: Date.now(),
    online: state.online,
    deviceIp: state.deviceIp,
    connectedSec: state.connectedAt ? Math.round((Date.now() - state.connectedAt) / 1000) : 0,
    lastSeenSec: state.lastSeen ? Math.round((Date.now() - state.lastSeen) / 1000) : -1,
    busy: state.busy,
    stats: state.stats,
    turns: state.turns.slice(0, 20),
    cfg,
  }
}

const PAGE = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>大肥鱼 · 控制台</title>
<style>
:root{color-scheme:light dark}
body{font-family:-apple-system,"Microsoft YaHei",sans-serif;margin:0;padding:14px;max-width:760px}
h1{font-size:18px;margin:0 0 10px}
.card{border:1px solid #bbb;border-radius:12px;padding:12px;margin-bottom:12px}
.big{font-size:20px;font-weight:700}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}
.on{background:#0a0}.off{background:#c33}
.meta{font-size:12px;opacity:.65;margin-top:4px}
table{width:100%;border-collapse:collapse;font-size:13px}
td{padding:6px 4px;border-bottom:1px solid #ddd;vertical-align:top}
tr:last-child td{border-bottom:0}
label{display:block;font-size:13px;margin:10px 0 4px}
input,textarea,select{width:100%;box-sizing:border-box;padding:8px;font-size:14px;border-radius:8px;border:1px solid #bbb;background:transparent;color:inherit}
.btn{margin-top:12px;padding:10px 16px;border:0;border-radius:9px;background:#2f6fed;color:#fff;font-size:15px}
.btn.sec{background:#666}
.me{opacity:.7}
.her{font-weight:600}
</style></head><body>
<h1>大肥鱼 · 控制台</h1>

<div class="card">
  <div><span id="dot" class="dot off"></span><span id="st" class="big">加载中…</span></div>
  <div class="meta" id="sub"></div>
  <div class="meta" id="stats"></div>
</div>

<div class="card">
  <b>最近对话</b>
  <table id="turns"><tr><td class="meta">暂无</td></tr></table>
  <button class="btn sec" onclick="clearTurns()">清空显示</button>
</div>

<div class="card">
  <b>可调参数</b>
  <label>静音判定（毫秒，越大越不容易打断）<input id="silenceMs" type="number" min="300" max="3000" step="50"></label>
  <label>最少说话帧数（越小越灵敏）<input id="minSpeechFrames" type="number" min="2" max="40" step="1"></label>
  <label>噪声底倍数（越小越容易触发）<input id="vadFloorMul" type="number" min="1.2" max="5" step="0.1"></label>
  <label>最低阈值（房间很吵时调大）<input id="vadMinThreshold" type="number" min="200" max="5000" step="100"></label>
  <label>休眠词（逗号分隔）<input id="sleepWords" type="text"></label>
  <label>连续对话（说完还能接着说）<select id="continueChat"><option value="true">开</option><option value="false">关</option></select></label>
  <label>TTS 采样率<select id="ttsSampleRate"><option>24000</option><option>16000</option></select></label>
  <label>TTS 码率<select id="ttsBitrate"><option>32k</option><option>24k</option><option>48k</option></select></label>
  <button class="btn" onclick="save()">保存（立即生效）</button>
  <div class="meta" id="saved"></div>
</div>

<script>
const $=id=>document.getElementById(id)
let cfgLoaded=false
async function refresh(){
  try{
    const r=await fetch('/xiaozhi/status',{cache:'no-store'})
    const d=await r.json()
    $('dot').className='dot '+(d.online?'on':'off')
    $('st').textContent=d.online?'通话中':(d.lastSeenSec>=0?'待机':'没见过设备')
    $('sub').textContent=d.online?('设备 '+d.deviceIp+' · 本次通话 '+(d.connectedSec>=0?d.connectedSec:'-')+' 秒'):
      (d.lastSeenSec>=0?('设备 '+d.deviceIp+' · 上次活动 '+(d.lastSeenSec<60?d.lastSeenSec+' 秒':Math.round(d.lastSeenSec/60)+' 分钟')+'前'):'还没有设备连过')
    const s=d.stats||{}
    $('stats').textContent='对话 '+s.turns+' 轮 · 平均识别 '+Math.round((s.asrTotalMs/Math.max(1,s.turns)))+' ms · 平均整轮 '+Math.round((s.replyTotalMs/Math.max(1,s.turns)))+' ms'
    const rows=(d.turns||[]).map(t=>'<tr><td class="me">'+(t.heard||'-')+'</td></tr><tr><td class="her">'+(t.reply||'-')+
      '<div class="meta">'+(t.asrMs||0)+'ms 识别 · '+(t.totalMs||0)+'ms 整轮'+(t.sleep?' · 休眠收线':'')+'</div></td></tr>').join('')
    $('turns').innerHTML=rows||'<tr><td class="meta">暂无</td></tr>'
    if(!cfgLoaded&&d.cfg){fill(d.cfg);cfgLoaded=true}
  }catch(e){$('st').textContent='连不上服务'}
}
function fill(c){
  $('silenceMs').value=c.silenceMs; $('minSpeechFrames').value=c.minSpeechFrames
  $('vadFloorMul').value=c.vadFloorMul; $('vadMinThreshold').value=c.vadMinThreshold
  $('sleepWords').value=(c.sleepWords||[]).join(',')
  $('continueChat').value=String(c.continueChat); $('ttsSampleRate').value=String(c.ttsSampleRate)
  $('ttsBitrate').value=c.ttsBitrate
}
async function save(){
  const body={
    silenceMs:Number($('silenceMs').value), minSpeechFrames:Number($('minSpeechFrames').value),
    vadFloorMul:Number($('vadFloorMul').value), vadMinThreshold:Number($('vadMinThreshold').value),
    sleepWords:$('sleepWords').value.split(/[,，]/).map(x=>x.trim()).filter(Boolean),
    continueChat:$('continueChat').value==='true', ttsSampleRate:Number($('ttsSampleRate').value),
    ttsBitrate:$('ttsBitrate').value,
  }
  const r=await fetch('/xiaozhi/config',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)})
  const d=await r.json()
  $('saved').textContent=d.ok?'已保存':'保存失败：'+(d.message||'')
  cfgLoaded=false
}
async function clearTurns(){ await fetch('/xiaozhi/turns/clear',{method:'POST'}); refresh() }
refresh(); setInterval(refresh,2000)
</script></body></html>`

export function handleHttp(req, res, u) {
  const p = u.pathname
  const json = (code, obj) => {
    const s = JSON.stringify(obj)
    res.writeHead(code, { 'content-type': 'application/json; charset=utf-8', 'content-length': Buffer.byteLength(s) })
    res.end(s)
  }
  if (p === '/xiaozhi/panel' || p === '/xiaozhi/panel/') {
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' })
    res.end(PAGE)
    return true
  }
  if (p === '/xiaozhi/status') {
    json(200, statusJson())
    return true
  }
  if (p === '/xiaozhi/turns/clear' && req.method === 'POST') {
    state.turns = []
    json(200, { ok: true })
    return true
  }
  if (p === '/xiaozhi/config' && req.method === 'POST') {
    let raw = ''
    req.on('data', (c) => { raw += c })
    req.on('end', () => {
      try {
        const body = JSON.parse(raw || '{}')
        const next = saveCfg(body)
        json(200, { ok: true, cfg: next })
      } catch (e) {
        json(200, { ok: false, message: String(e.message || e) })
      }
    })
    return true
  }
  return false
}
