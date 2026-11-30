# 给音频链路加"垫场句"：一说完立刻出声，掩掉识别+模型的延迟
import os, shutil

p = r'C:\Users\Ayan\Desktop\大肥鱼\robot\relay\xiaozhi-server.mjs'
shutil.copy2(p, r'D:\Aurabot\work\esp32\xiaozhi-server.before-filler.mjs')
s = open(p, encoding='utf-8').read()
log = []

helper = '''
// 垫场句：预先编好的「嗯…」Opus 包，说完立刻放，掩盖识别和模型的等待
let FILLER_PACKETS = []
const FILLER_DIR = path.join(process.env.USERPROFILE || '', '.dsh', 'plugins-data', 'aurabot', 'modules-data', 'robot', 'filler')
async function buildFillers() {
  try {
    if (!fs.existsSync(FILLER_DIR)) { console.log('[xz] 没有垫场句目录'); return }
    const files = fs.readdirSync(FILLER_DIR).filter((f) => /\\.(mp3|wav|ogg)$/i.test(f))
    for (const f of files.slice(0, 6)) {
      const pkt = await mp3ToOpusPackets(path.join(FILLER_DIR, f))
      if (pkt.length) FILLER_PACKETS.push(pkt)
    }
    console.log('[xz] 垫场句就绪', FILLER_PACKETS.length, '条')
  } catch (e) { console.log('[xz] 垫场句构建失败', e.message) }
}
'''

if 'FILLER_PACKETS' not in s:
    s = s.replace('async function askDsh(wavBuf) {', helper + '\nasync function askDsh(wavBuf) {', 1)
    log.append('加入垫场句构建')

old = """    busy = true; listening = false; state.busy = true
    const t0 = Date.now()
    log('识别中…', (pcm.length / 32000).toFixed(1), 's')"""
new = """    busy = true; listening = false; state.busy = true
    const t0 = Date.now()
    log('识别中…', (pcm.length / 32000).toFixed(1), 's')
    // 立刻放垫场句，别让人干等
    let fillerStarted = false
    if (FILLER_PACKETS.length) {
      try {
        sendJson({ session_id: sessionId, type: 'tts', state: 'start' })
        const pk = FILLER_PACKETS[Math.floor(Math.random() * FILLER_PACKETS.length)]
        fillerStarted = true
        for (const one of pk) { ws.send(one); await new Promise((r) => setTimeout(r, 55)) }
      } catch (e) { log('垫场句播放失败', e.message) }
    }"""
if old in s:
    s = s.replace(old, new)
    log.append('finish() 注入垫场句')
else:
    log.append('!! finish 片段没匹配')

old2 = "      sendJson({ session_id: sessionId, type: 'tts', state: 'start' })\n      if (r.voiceFile && encoder) {"
new2 = "      if (!fillerStarted) sendJson({ session_id: sessionId, type: 'tts', state: 'start' })\n      if (r.voiceFile) {"
if old2 in s:
    s = s.replace(old2, new2)
    log.append('避免重复 tts start')
else:
    log.append('!! tts start 片段没匹配')

s = s.replace("server.listen(WS_PORT, '0.0.0.0', () => {", "buildFillers()\nserver.listen(WS_PORT, '0.0.0.0', () => {", 1)

open(p, 'w', encoding='utf-8', newline='').write(s)
print('\n'.join(log))
