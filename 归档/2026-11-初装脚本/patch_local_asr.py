# 机器人改成优先用本地 faster-whisper 识别，失败再退回小米云端
import os, shutil

p = os.path.join(os.path.expanduser('~'), '.dsh', 'plugins-data', 'aurabot', 'modules', 'robot', 'index.mjs')
shutil.copy2(p, r'D:\Aurabot\work\esp32\robot-index.before-localasr.mjs')
s = open(p, encoding='utf-8').read()

anchor = "    /** 调小米 ASR：不知道官方写法，挨个试，第一个出文字的就用 */"
if '本地 faster-whisper' not in s:
    block = '''    /** 本地 faster-whisper（D:\\Aurabot\\work\\esp32\\asr_server.py，端口 8767） */
    async function transcribeLocal(wavBuf) {
      try {
        const r = await fetch('http://127.0.0.1:8767/asr', {
          method: 'POST',
          headers: { 'content-type': 'audio/wav' },
          body: wavBuf,
          signal: AbortSignal.timeout(20000),
        })
        const j = await r.json()
        if (j && j.ok && j.text) return { text: String(j.text).trim(), shape: 'local', ms: j.ms }
        return null
      } catch (e) {
        log.warn('robot: 本地ASR不可用 ' + ((e && e.message) || e))
        return null
      }
    }

'''
    s = s.replace(anchor, block + anchor, 1)

old = "    async function transcribe(wavBuf) {\n      const cfg = readTtsCfg()"
new = """    async function transcribe(wavBuf) {
      // 1) 先试本地识别（快、免费、不走网）
      const local = await transcribeLocal(wavBuf)
      if (local) {
        log.info(`robot: 本地ASR ${local.ms}ms → ${local.text.slice(0, 30)}`)
        return local
      }
      // 2) 退回小米云端
      const cfg = readTtsCfg()"""
if old in s:
    s = s.replace(old, new, 1)
    print('已改为本地优先')
else:
    print('!! transcribe 开头没匹配')

open(p, 'w', encoding='utf-8', newline='').write(s)
