# 给 TTS 加缓存：同一句话（同音色）说第二次直接复用音频文件
import os, shutil, re

p = os.path.join(os.path.expanduser('~'), '.dsh', 'plugins-data', 'aurabot', 'modules', 'robot', 'index.mjs')
shutil.copy2(p, r'D:\Aurabot\work\esp32\robot-index.before-ttscache.mjs')
s = open(p, encoding='utf-8').read()

if 'tts-cache.json' not in s:
    helper = '''
    // ---- TTS 缓存：同样的句子 + 同样的音色，第二次直接用上次的音频 ----
    const TTS_CACHE_FILE = () => path.join(api.dataDir(), 'tts-cache.json')
    let ttsCache = null

    function loadTtsCache() {
      if (ttsCache) return ttsCache
      try { ttsCache = JSON.parse(fs.readFileSync(TTS_CACHE_FILE(), 'utf8')) } catch { ttsCache = {} }
      return ttsCache
    }

    function saveTtsCache() {
      try {
        fs.mkdirSync(api.dataDir(), { recursive: true })
        const keys = Object.keys(ttsCache || {})
        if (keys.length > 400) keys.slice(0, keys.length - 400).forEach((k) => delete ttsCache[k])
        fs.writeFileSync(TTS_CACHE_FILE(), JSON.stringify(ttsCache), 'utf8')
      } catch (e) { log.warn('robot: 写TTS缓存失败 ' + e.message) }
    }
'''
    anchor = "    // ---------- 垫场句：先把\"嗯…\"放出来，别让人干等 ----------"
    if anchor in s:
        s = s.replace(anchor, helper + '\n' + anchor, 1)
    else:
        print('!! 垫场句锚点没找到')

    old = """      const tts = api.use('tts-api')
      if (tts && typeof tts.synth === 'function') {"""
    new = """      const tts = api.use('tts-api')
      const cacheKey = (sample ? sample.name : 'auto') + '|' + spoken
      const cacheFile = (loadTtsCache()[cacheKey] || {}).file
      if (cacheFile && fs.existsSync(cacheFile)) {
        log.info('robot: TTS 命中缓存 ' + spoken.slice(0, 16))
        return { ok: true, spoken, voiceFile: cacheFile, engine: 'cache', sampleName: sample ? sample.name : null, ttsMs: 0, cached: true }
      }
      if (tts && typeof tts.synth === 'function') {"""
    if old in s:
        s = s.replace(old, new, 1)
        print('已加缓存读取')
    else:
        print('!! synth 片段没匹配')

    old2 = """        const cur = sample || ttsCurrentSample()
        return { ok: true, spoken, voiceFile: r.file,"""
    new2 = """        const cur = sample || ttsCurrentSample()
        try { loadTtsCache()[cacheKey] = { file: r.file, at: Date.now() }; saveTtsCache() } catch {}
        return { ok: true, spoken, voiceFile: r.file,"""
    if old2 in s:
        s = s.replace(old2, new2, 1)
        print('已加缓存写入')
    else:
        print('!! 返回片段没匹配')

open(p, 'w', encoding='utf-8', newline='').write(s)
