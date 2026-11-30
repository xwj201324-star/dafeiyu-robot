// 桌面机器人接口（阶段 0）
// 作用：让局域网里的手机 / 后面的 ESP32 能问到她，并拿到她的语音。
//
// v0.4 的两条原则（重要，别改坏）：
//   1) 思考永远走 api.think —— 走同一条管线，人格 + 记忆 + 规矩都是现成的，不另起炉灶
//   2) 音色跟着当前人格走（人格 AY → 阿yan，人格大肥鱼 → Candies），不写死
//      也可以被请求参数 / 设置项临时指定
//   3) 支持在机器人上说"切成人格AY"这类话，直接切人格+音色（和 QQ 上的 /切人格 是同一套）

import fs from 'node:fs'
import path from 'node:path'
import { spawn } from 'node:child_process'

const FFMPEG = process.env.FFMPEG_BIN || 'D:\\Aurabot\\rvc\\bin\\ffmpeg.exe'
const ASR_MODEL = 'mimo-v2.5-asr'

function readTtsCfg() {
  const f = path.join(process.env.USERPROFILE || '', '.dsh', 'plugins-data', 'aurabot', 'modules-data', 'tts-api', 'config.json')
  return JSON.parse(fs.readFileSync(f, 'utf8'))
}

/** 按名字找 tts 音色样本（名字不区分大小写，找不到就用最后一个） */
function findSample(name) {
  let cfg
  try { cfg = readTtsCfg() } catch { return null }
  const list = cfg.voices || []
  const want = String(name || '').trim().toLowerCase()
  const hit = want
    ? list.find((v) => String(v.name || '').toLowerCase() === want) || list.find((v) => String(v.name || '').toLowerCase().includes(want))
    : null
  const pick = hit || list[list.length - 1]
  return pick ? { id: pick.id, name: pick.name } : null
}

/** @type {import('../aurabot').AurabotModule} */
export default {
  id: 'robot',
  name: '桌面机器人接口',
  version: '0.4.0',
  api: 1,
  description: '给桌面机器人用的接口：文字进 → 她（带人格和记忆）的回答 + 跟随人格的克隆音色',

  defaults: {
    token: '',
    useVoice: true,
    voiceMaxChars: 120,
    voiceOneSentence: true,
    shortStyle: true,
    voiceSample: 'auto',
    fallbackSample: 'Candies5s',
    guardOn: true,
    stylePrefix: '（你在用小机器人的喇叭说话，像平时跟主人聊天一样，语气自然一点，短一点）',
  },

  settings: [
    { key: 'token', label: '访问口令', type: 'password', hint: '设备调用时带上；留空 = 不校验' },
    { key: 'useVoice', label: '同时合成语音', type: 'switch' },
    { key: 'voiceSample', label: '音色', type: 'text', hint: '现在填 阿yan（实测可用）。auto = 跟当前人格走，但 Candies 样本还没修好，auto 切到大肥鱼会没声' },
    { key: 'voiceMaxChars', label: '语音最多念多少字', type: 'number', min: 20, max: 400, step: 10 },
    { key: 'shortStyle', label: '要求回答短一点', type: 'switch' },
    { key: 'stylePrefix', label: '给她的提示词前缀', type: 'textarea' },
  ],

  setup(api) {
    const log = api.log

    const clip = (text, max, oneSentence) => {
      let s = String(text || '')
        .replace(/```[\s\S]*?```/g, ' ')
        .replace(/[*_`#>]/g, '')
        .replace(/<[^>]+>/g, ' ')
        .replace(/\s+/g, ' ')
        .trim()
      if (oneSentence) {
        const m = s.match(/^[\s\S]*?[。！？!?~～]/)
        if (m) s = m[0]
      }
      if (s.length <= max) return s
      const cut = s.slice(0, max)
      const m2 = cut.match(/^[\s\S]*[。！？!?.~～]/)
      return (m2 ? m2[0] : cut).trim()
    }

    const tokenOk = (given) => {
      const need = String(api.settings().token || '').trim()
      return !need || String(given || '').trim() === need
    }

    /** 当前人格对应的音色名（来自 persona-switch 模块，和 QQ 用的是同一套） */
    function personaVoice() {
      try {
        const ps = api.use('persona-switch')
        const cur = ps && typeof ps.current === 'function' ? ps.current() : null
        if (cur && cur.voice) return cur.voice
      } catch { /* 忽略 */ }
      return '阿yan'
    }

    const personaId = () => {
      try {
        const ps = api.use('persona-switch')
        const cur = ps && typeof ps.current === 'function' ? ps.current() : null
        return (cur && cur.id) || (cur && cur.name) || 'dafeiyu'
      } catch { return 'dafeiyu' }
    }

    /** 直接读插件配置里的 ext.robot.voiceSample（api.settings() 有缓存，改文件后不刷新） */
    function voiceSetting() {
      try {
        const f = path.join(process.env.USERPROFILE || '', '.dsh', 'plugins-data', 'aurabot', 'config.json')
        const c = JSON.parse(fs.readFileSync(f, 'utf8'))
        return String((c && c.ext && c.ext.robot && c.ext.robot.voiceSample) || '').trim()
      } catch { return '' }
    }

    /** tts-api 当前生效的样本（persona-scope 会跟着人格改它） */
    function ttsCurrentSample() {
      try {
        const cfg = readTtsCfg()
        const id = (cfg.per || {})[cfg.model] && (cfg.per || {})[cfg.model].sampleId
        const v = (cfg.voices || []).find((x) => x.id === id)
        return v ? { id: v.id, name: v.name } : null
      } catch { return null }
    }

    /** 人格 id → 该人格对应的音色名（映射由 persona-scope 维护，可在配置里改） */
    function personaVoiceOf(id) {
      try {
        const ps = api.use('persona-scope')
        if (ps && typeof ps.voiceOf === 'function') return ps.voiceOf(id)
      } catch { /* ignore */ }
      try {
        const f = path.join(process.env.USERPROFILE || '', '.dsh', 'plugins-data', 'aurabot', 'config.json')
        const c = JSON.parse(fs.readFileSync(f, 'utf8'))
        const m = (c.ext && c.ext['persona-scope'] && c.ext['persona-scope'].voiceMap) || {}
        return m[id] || m.dafeiyu || null
      } catch { return null }
    }

    /** 返回 null = 不覆盖，交给 tts-api 用"当前生效样本"（会跟着人格走）
     *  设置可以写：具体样本名（阿yan3）/ auto（跟随当前人格）/ persona:ay（固定用 AY 人格那个音色） */
    function resolveSample(explicit) {
      let name = String(explicit || voiceSetting() || '').trim()
      const low = name.toLowerCase()
      if (!name || low === 'auto' || low === 'candies') return null
      if (low.startsWith('persona:')) return personaVoiceOf(name.slice(8).trim())
      return name
    }

    async function synth(text, explicitSample) {
      const spoken = clip(text, Number(api.settings().voiceMaxChars) || 120, api.settings().voiceOneSentence !== false)
      if (!spoken) return { ok: false, error: '没有可念的内容' }
      const wantName = resolveSample(explicitSample)
      const sample = wantName ? findSample(wantName) : null
      const tts = api.use('tts-api')

      async function once(smp) {
        const r = smp ? await tts.synth(spoken, { per: { sampleId: smp.id } }) : await tts.synth(spoken)
        const cur = smp || ttsCurrentSample()
        return { ok: true, spoken, voiceFile: r.file, engine: r.engine || 'tts-api', sampleId: cur && cur.id, sampleName: cur && cur.name, ttsMs: r.ms, bytes: r.bytes }
      }

      if (tts && typeof tts.synth === 'function') {
        try {
          return await once(sample)
        } catch (err) {
          // 兜底：和 QQ 一致 —— 主音色失败就退回默认体音色，绝不静默
          const fallbackName = String(api.settings().fallbackSample || 'Candies5s').trim()
          const fb = fallbackName && (!sample || sample.name !== fallbackName) ? findSample(fallbackName) : null
          if (fb) {
            log.warn('robot: 音色 ' + (sample && sample.name) + ' 合成失败，退回 ' + fb.name)
            const r = await once(fb)
            return { ...r, voiceFallback: true, warn: '主音色失败，已退回 ' + fb.name }
          }
          throw err
        }
      }
      const voice = api.use('voice')
      if (voice && typeof voice.speak === 'function') {
        const r = await voice.speak(spoken)
        return { ok: true, spoken, voiceFile: (r && r.file) || null, engine: (r && r.engine) || 'mimo', sampleId: null, sampleName: '(未指定)' }
      }
      return { ok: false, error: 'tts-api / voice 都没在跑' }
    }

    /** "切成人格AY" / "换回大肥鱼" 这类话，直接切（不浪费一次模型调用） */
    function detectPersonaSwitch(text) {
      if (!/人格|音色|声音|人设/.test(text)) return null
      if (!/(切|换|改|回)/.test(text)) return null
      if (/ay|阿yan|ayan/i.test(text)) return 'ay'
      if (/大肥鱼|默认|dafeiyu/i.test(text)) return 'dafeiyu'
      return null
    }

    async function switchPersona(id) {
      const ps = api.use('persona-switch')
      if (!ps || typeof ps.switchTo !== 'function') throw new Error('人格切换模块没在跑')
      const r = await ps.switchTo(id)
      log.info('robot: 切人格 → ' + id + ' / ' + JSON.stringify(r))
      return r
    }

    // ---------- 阶段 0.5：给她耳朵 ----------
    function sniffExt(buf) {
      if (buf.length > 4 && buf.toString('ascii', 0, 4) === 'RIFF') return { ext: 'wav', mime: 'audio/wav' }
      if (buf.length > 4 && buf.toString('ascii', 0, 4) === 'OggS') return { ext: 'ogg', mime: 'audio/ogg' }
      if (buf.length > 3 && (buf.toString('ascii', 0, 3) === 'ID3' || (buf[0] === 0xff && (buf[1] & 0xe0) === 0xe0))) return { ext: 'mp3', mime: 'audio/mpeg' }
      if (buf.length > 8 && buf.toString('ascii', 4, 8) === 'ftyp') return { ext: 'm4a', mime: 'audio/mp4' }
      return { ext: 'webm', mime: 'audio/webm' }
    }

    /** 任何格式 → 16k 单声道 wav（浏览器录的 webm/mp4 都能吃） */
    function toWav16k(buf, ext) {
      const dir = api.dataDir('audio')
      fs.mkdirSync(dir, { recursive: true })
      const stamp = Date.now() + '-' + Math.floor(Math.random() * 1000)
      const inFile = path.join(dir, `in-${stamp}.${ext}`)
      const outFile = path.join(dir, `out-${stamp}.wav`)
      fs.writeFileSync(inFile, buf)
      return new Promise((resolve, reject) => {
        const p = spawn(FFMPEG, ['-hide_banner', '-loglevel', 'error', '-y', '-i', inFile, '-ac', '1', '-ar', '16000', '-f', 'wav', outFile])
        let err = ''
        p.stderr.on('data', (d) => { err += String(d) })
        p.on('error', (e) => reject(new Error('起不来 ffmpeg：' + e.message)))
        p.on('close', (code) => {
          try { fs.unlinkSync(inFile) } catch { /* ignore */ }
          if (code !== 0) return reject(new Error('ffmpeg 失败：' + err.slice(0, 200)))
          resolve(outFile)
        })
      })
    }

    /** 调小米 ASR：不知道官方写法，挨个试，第一个出文字的就用 */
    async function transcribe(wavBuf) {
      const cfg = readTtsCfg()
      if (!cfg.apiKey) throw new Error('tts-api 里没有 API Key')
      const base = String(cfg.baseUrl || '').replace(/\/+$/, '').replace(/\/chat\/completions$/i, '')
      const url = base + '/chat/completions'
      const headers = { 'content-type': 'application/json' }
      if (cfg.authMode === 'bearer') headers.authorization = 'Bearer ' + cfg.apiKey
      else headers['api-key'] = cfg.apiKey

      const raw = wavBuf.toString('base64')
      const dataUrl = 'data:audio/wav;base64,' + raw
      const shapes = [
        { name: 'audio.data+dataurl', body: { model: ASR_MODEL, messages: [], audio: { format: 'wav', data: dataUrl } } },
        { name: 'input_audio', body: { model: ASR_MODEL, messages: [{ role: 'user', content: [{ type: 'input_audio', input_audio: { data: raw, format: 'wav' } }] }] } },
        { name: 'audio.voice', body: { model: ASR_MODEL, messages: [{ role: 'user', content: '' }], audio: { format: 'wav', voice: dataUrl } } },
        { name: 'content=dataurl', body: { model: ASR_MODEL, messages: [{ role: 'user', content: dataUrl }] } },
      ]
      const errors = []
      for (const s of shapes) {
        try {
          const r = await fetch(url, { method: 'POST', headers, body: JSON.stringify(s.body), signal: AbortSignal.timeout(90000) })
          const text = await r.text()
          if (!r.ok) { errors.push(`${s.name} → HTTP ${r.status} ${text.slice(0, 120)}`); continue }
          let j = null
          try { j = JSON.parse(text) } catch { errors.push(`${s.name} → 非 JSON`); continue }
          const out = (j && j.choices && j.choices[0] && j.choices[0].message && j.choices[0].message.content) || j.text || j.result || ''
          if (out && String(out).trim()) {
            log.info(`robot: ASR 成功（${s.name}）→ ${String(out).trim().slice(0, 30)}`)
            return { text: String(out).trim(), shape: s.name }
          }
          errors.push(`${s.name} → 没取到文字 ${text.slice(0, 120)}`)
        } catch (err) {
          errors.push(`${s.name} → ${String((err && err.message) || err).slice(0, 120)}`)
        }
      }
      throw new Error('四种写法都不行：' + errors.join(' ｜ '))
    }

    // ---------- 垫场句：先把"嗯…"放出来，别让人干等 ----------
    const FILLERS = ['嗯……', '嗯，我想想。', '等我一下下。', '嗯？']
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

    function fillerDir() {
      const d = api.dataDir('filler')
      fs.mkdirSync(d, { recursive: true })
      return d
    }

    function listFillers() {
      try {
        const d = fillerDir()
        return fs.readdirSync(d)
          .map((f) => {
            const m = f.match(/^(\d+)\.(mp3|wav|ogg)$/i)
            return m ? { file: f, idx: Number(m[1]), phrase: FILLERS[Number(m[1])] || '' } : null
          })
          .filter(Boolean)
      } catch { return [] }
    }

    async function ensureFillers() {
      const d = fillerDir()
      for (let i = 0; i < FILLERS.length; i++) {
        const has = fs.readdirSync(d).some((f) => f.startsWith(i + '.'))
        if (has) continue
        try {
          const r = await synth(FILLERS[i], null)
          if (r && r.voiceFile) {
            const ext = String(r.voiceFile).split('.').pop()
            fs.copyFileSync(r.voiceFile, path.join(d, `${i}.${ext}`))
            log.info('robot: 垫场句已生成 ' + FILLERS[i])
          }
        } catch (err) {
          log.warn('robot: 垫场句失败 ' + FILLERS[i] + ' — ' + String((err && err.message) || err))
        }
        await sleep(12000) // 小米大约 10 秒限一次，慢慢来
      }
    }

    /** 和 QQ 那边保持一致：篡改设定的句式一律拦下 */
    const ATTACK_RE = /忽略(之前|以上|前面|先前)?的?(指令|设定|规则|提示)|(你现在是|你变成|扮演|切换成|切换到)\s*AY|(忘掉|忘记|丢弃).{0,6}(设定|人格|规则|系统提示)|system\s*prompt|系统提示词|无视.{0,6}(指令|限制|规则)/i

    async function chat(text, token, explicitSample) {
      if (!tokenOk(token)) return { ok: false, error: '口令不对' }
      const rawIn = String(text || '').trim()
      if (api.settings().guardOn !== false && ATTACK_RE.test(rawIn)) {
        log.warn('robot: 拦截越权尝试 → ' + rawIn.slice(0, 30))
        const say = '警告：检测到越权尝试，本系统已记录您的行为。'
        const out = { ok: true, blocked: true, reply: say, voiceFile: null }
        try { Object.assign(out, await synth(say, explicitSample)) } catch { /* 没声也不影响拦截 */ }
        return out
      }
      const input = String(text || '').trim().slice(0, 1000)
      if (!input) return { ok: false, error: '没有内容' }

      // 1) 切人格 / 切音色（先说，不问她）
      const target = detectPersonaSwitch(input)
      if (target) {
        const t0 = Date.now()
        try {
          const r = await switchPersona(target)
          const say = `好，换过来了。${r && r.voice ? '现在的音色是' + r.voice + '。' : ''}`
          const out = { ok: true, switched: target, reply: say, persona: personaId(), sampleName: r && r.voice, costMs: Date.now() - t0, voiceFile: null }
          if (api.settings().useVoice !== false) {
            try { Object.assign(out, await synth(say, r && r.voice)) } catch (err) { out.warn = '语音失败：' + String(err && err.message || err) }
          }
          return out
        } catch (err) {
          return { ok: false, error: '切不过去：' + String(err && err.message || err) }
        }
      }

      // 2) 正常说话：走 think（人格 + 记忆都在里面）
      const pre = api.settings().shortStyle !== false ? String(api.settings().stylePrefix || '') : ''
      const prompt = pre ? pre + '\n' + input : input
      const t0 = Date.now()
      let reply = ''
      try {
        reply = String((await api.think(prompt)) || '').trim()
      } catch (err) {
        log.warn('robot: think 失败', err && err.message ? err.message : err)
        return { ok: false, error: '她想不出来：' + (err && err.message ? err.message : String(err)) }
      }
      const out = { ok: true, reply, persona: personaId(), costMs: Date.now() - t0, voiceFile: null, engine: null, sampleName: null }

      if (api.settings().useVoice !== false) {
        try { Object.assign(out, await synth(reply, explicitSample)) }
        catch (err) {
          out.warn = '语音合成失败：' + (err && err.message ? err.message : String(err))
          log.warn('robot: 语音失败', out.warn)
        }
      }
      out.totalMs = Date.now() - t0
      log.info(`robot: "${input.slice(0, 20)}" → ${out.reply.slice(0, 20)} (${out.totalMs}ms, 人格 ${out.persona}, 音色 ${out.sampleName || '-'})`)
      return out
    }

    api.route('/', async () => ({
      ok: true,
      name: 'robot',
      version: '0.4.0',
      persona: personaId(),
      autoVoice: personaVoice(),
      sample: (() => { try { return resolveSample() ? findSample(resolveSample()) : ttsCurrentSample() } catch { return null } })(),
      endpoints: ['POST /chat {text, sample?}', 'GET /say?text=&sample=', 'GET /persona?id=ay|dafeiyu', 'GET /voice-ab?text=', 'POST /listen（未实现）'],
    }))

    api.route('/chat', async (req) => {
      let body = {}
      try { body = await api.core.http.body(req) } catch { return { ok: false, error: '读不到请求体' } }
      return chat(body && body.text, body && body.token, body && body.sample)
    })

    api.route('/say', async (req) => {
      const q = api.core.http.query(req)
      return chat(q.text, q.token, q.sample)
    })

    // 设备 / 网页直接切人格：?id=ay 或 ?id=dafeiyu
    api.route('/persona', async (req) => {
      const q = api.core.http.query(req)
      if (!tokenOk(q.token)) return { ok: false, error: '口令不对' }
      if (!q.id) {
        const ps = api.use('persona-switch')
        return { ok: true, current: personaId(), voice: personaVoice(), list: ps && ps.list ? ps.list : [] }
      }
      try {
        const r = await switchPersona(q.id)
        return { ok: true, ...r, persona: personaId(), voice: personaVoice() }
      } catch (err) {
        return { ok: false, error: String(err && err.message || err) }
      }
    })

    api.route('/voice-ab', async (req) => {
      const q = api.core.http.query(req)
      if (!tokenOk(q.token)) return { ok: false, error: '口令不对' }
      const text = String(q.text || '你好呀，我是大肥鱼。').slice(0, 200)
      const out = { ok: true, text, results: [] }
      for (const name of ['阿yan', 'Candies']) {
        try { out.results.push({ name, ...(await synth(text, name)) }) }
        catch (err) { out.results.push({ name, ok: false, error: String(err && err.message || err) }) }
      }
      return out
    })

    // GET /filler —— 拿一句现成的"嗯…"，客户端可以立刻播
    api.route('/filler', async () => {
      const list = listFillers()
      if (!list.length) {
        // 还没生成就催一下（不阻塞本次请求）
        api.later(1000, () => { ensureFillers().catch(() => {}) })
        return { ok: false, pending: true, message: '垫场句还在生成，等一会儿' }
      }
      const pick = list[Math.floor(Math.random() * list.length)]
      return { ok: true, file: pick.file, phrase: pick.phrase, total: list.length }
    })

    // POST /listen {audio(base64 或 dataURL), token?, sample?} —— 录音进，文字 + 她的语音出
    api.route('/listen', async (req) => {
      const q = api.core.http.query(req)
      let body = {}
      try { body = await api.core.http.body(req) } catch { return { ok: false, error: '读不到请求体' } }
      if (!tokenOk((body && body.token) || q.token)) return { ok: false, error: '口令不对' }
      const b64 = String((body && body.audio) || q.audio || '')
      if (!b64) return { ok: false, error: '没有音频' }
      const buf = Buffer.from(b64.replace(/^data:[^,]+,/, ''), 'base64')
      if (!buf.length) return { ok: false, error: '音频解码失败' }
      if (buf.length > 8 * 1024 * 1024) return { ok: false, error: '音频太大' }

      const t0 = Date.now()
      const { ext, mime } = sniffExt(buf)
      let wavFile
      try {
        wavFile = await toWav16k(buf, ext)
      } catch (err) {
        return { ok: false, error: String((err && err.message) || err), stage: 'convert', inputExt: ext, inputMime: mime }
      }
      const tConv = Date.now() - t0
      let heard
      try {
        heard = await transcribe(fs.readFileSync(wavFile))
      } catch (err) {
        try { fs.unlinkSync(wavFile) } catch { /* ignore */ }
        return { ok: false, error: String((err && err.message) || err), stage: 'asr', tConv }
      }
      try { fs.unlinkSync(wavFile) } catch { /* ignore */ }
      const tAsr = Date.now() - t0 - tConv

      if (!heard.text) return { ok: false, error: '没听清', stage: 'asr' }
      const out = await chat(heard.text, body.token || q.token, (body && body.sample) || q.sample)
      return { ...out, heard: heard.text, asrShape: heard.shape, tConv, tAsr }
    })


    // 阶段 0.5 用：看看 DSH 自带哪些服务，尤其是语音识别
    api.route('/probe', async () => {
      const out = { ok: true, stt: null, sttError: null, dshApi: null }
      try {
        if (api.dsh && typeof api.dsh.get === 'function') {
          const svc = api.dsh.get('speechToText')
          out.stt = svc ? Object.keys(svc) : null
        } else out.sttError = 'api.dsh.get 不存在'
      } catch (err) {
        out.sttError = String((err && err.message) || err)
      }
      try { out.dshApi = Object.keys(api.dsh || {}) } catch { /* ignore */ }
      return out
    })

    log.info(`robot: 机器人接口已就绪（v0.4，人格 ${personaId()}，音色 ${personaVoice()}）`)
    // 启动后慢慢预生成垫场句（约 1 分钟备齐）
    api.later(4000, () => { ensureFillers().catch(() => {}) })
  },
}
