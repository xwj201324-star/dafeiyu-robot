# 翻唱：唱不了就早点说，不要等半天才报错（只加前置检查和超时，不动主流程）
import os, shutil

p = os.path.join(os.path.expanduser('~'), '.dsh', 'plugins-data', 'aurabot', 'modules', 'song', 'index.mjs')
bk = r'D:\Aurabot\work\backup\2026-11-06'
os.makedirs(bk, exist_ok=True)
shutil.copy2(p, os.path.join(bk, 'song-index-before-failfast.mjs'))

s = open(p, encoding='utf-8').read()
log = []

# 1) 加一个"是不是没人生"的判断
anchor1 = "    /** 先按歌名表判 */"
helper = """    /** 明显没人声的版本（伴奏/纯音乐/钢琴版…），这类直接别开始唱 */
    function looksInstrumental(text) {
      return /伴奏|纯音乐|instrumental|karaoke|无人声|off ?vocal|钢琴版|八音盒|吉他版|古筝版|尤克里里/i.test(String(text || ''))
    }

"""
if anchor1 in s and 'looksInstrumental' not in s:
    s = s.replace(anchor1, helper + anchor1, 1)
    log.append('加了 looksInstrumental')

# 2) execute 里加前置检查 + 总超时
old = """        let best = null
        try {
          best = await pickBest(name)
        } catch (e) {
          api.log.warn('挑音源失败，用默认搜索：' + e.message)
        }
        const p = await pitchForSong(name, best, pitch)
        markSongRequest(target)
        api.log.info(`翻唱：${name} → 发给 ${target} · 音源「${best ? `${best.name} / ${best.artists}` : '默认'}」 pitch ${p}`)
        return song.request({ song: name, songId: best && best.id, pitch: p, chatId: target })"""
new = """        let best = null
        try {
          best = await pickBest(name)
        } catch (e) {
          api.log.warn('挑音源失败，用默认搜索：' + e.message)
        }
        // 前置检查：搜不到 / 只有伴奏版，立刻说，别进入两三分钟的流程
        if (!best) {
          return { ok: false, message: `没搜到《${name}》，换个歌名或者带上歌手名再试试` }
        }
        if (looksInstrumental(`${best.name || ''} ${best.artists || ''}`)) {
          api.log.info(`翻唱拦下：《${name}》只找到没人声的版本（${best.name}）`)
          return { ok: false, message: `《${name}》只找到伴奏/纯音乐版本，唱不了，换一首吧` }
        }
        const p = await pitchForSong(name, best, pitch)
        markSongRequest(target)
        api.log.info(`翻唱：${name} → 发给 ${target} · 音源「${best.name} / ${best.artists}」 pitch ${p}`)

        // 总超时：卡太久就直接认输，别让她一直"在弄"
        const sec = Number((api.config().song || {}).timeoutSec) || 180
        const job = song.request({ song: name, songId: best && best.id, pitch: p, chatId: target })
        if (job && typeof job.then === 'function') {
          const timer = new Promise((resolve) => {
            setTimeout(() => {
              api.log.warn(`翻唱超时（${sec}s），放弃：《${name}》`)
              resolve({ ok: false, message: `《${name}》弄了太久还没出来，我先放掉，换一首吧` })
            }, sec * 1000)
          })
          return await Promise.race([job, timer])
        }
        return job"""
if old in s:
    s = s.replace(old, new)
    log.append('execute 加了前置检查 + 超时')
else:
    log.append('!! execute 片段没匹配上')

open(p, 'w', encoding='utf-8', newline='').write(s)
print('\n'.join(log))
