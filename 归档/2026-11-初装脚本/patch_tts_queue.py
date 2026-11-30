# TTS 限流治理：请求之间保持最小间隔，避免撞 429 后干等 30 秒
import os, shutil

p = os.path.join(os.path.expanduser('~'), '.dsh', 'plugins-data', 'aurabot', 'modules', 'robot', 'index.mjs')
shutil.copy2(p, r'D:\Aurabot\work\esp32\robot-index.before-ttsq.mjs')
s = open(p, encoding='utf-8').read()

helper = '''
    // ---- TTS 排队：小米接口大约 10 秒只放一次，撞上去要等 30 秒重试 ----
    // 所以主动排队：距上次不足 minInterval 就先等，宁可排 3 秒也不撞墙
    let ttsLastAt = 0
    let ttsQueue = Promise.resolve()

    function ttsRun(fn) {
      const run = ttsQueue.then(async () => {
        const gapMs = Math.max(0, (Number(robotCfg('ttsMinIntervalSec', 9)) || 9) * 1000 - (Date.now() - ttsLastAt))
        if (gapMs > 200) {
          log.info(`robot: TTS 排队 ${Math.round(gapMs / 1000)}s`)
          await new Promise((r) => setTimeout(r, gapMs))
        }
        try { return await fn() } finally { ttsLastAt = Date.now() }
      })
      ttsQueue = run.catch(() => {})
      return run
    }
'''

anchor = "    /** 和 QQ 那边保持一致：篡改设定的句式一律拦下 */"
if 'ttsRun' not in s and anchor in s:
    s = s.replace(anchor, helper + '\n' + anchor, 1)
    print('加排队器')

old = """        const r = sample ? await tts.synth(spoken, { per: { sampleId: sample.id } }) : await tts.synth(spoken)"""
new = """        const r = await ttsRun(() => (sample ? tts.synth(spoken, { per: { sampleId: sample.id } }) : tts.synth(spoken)))"""
if old in s:
    s = s.replace(old, new, 1)
    print('主路径接入排队')
else:
    print('!! 主路径没匹配')

open(p, 'w', encoding='utf-8', newline='').write(s)
