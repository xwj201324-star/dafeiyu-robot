# 增量补丁：人格↔音色 映射改为配置驱动 + 加接口（不重写任何模块）
import os, re, shutil, json, datetime

HOME = os.path.expanduser('~')
AB = os.path.join(HOME, '.dsh', 'plugins-data', 'aurabot')
MOD = os.path.join(AB, 'modules')
BK = r'D:\Aurabot\work\backup\2026-11-06\voice-map'
os.makedirs(BK, exist_ok=True)

def rd(p):
    with open(p, encoding='utf-8') as f:
        return f.read()

def wr(p, s):
    with open(p, 'w', encoding='utf-8', newline='') as f:
        f.write(s)

def backup(p):
    shutil.copy2(p, os.path.join(BK, os.path.basename(os.path.dirname(p)) + '-' + os.path.basename(p)))

report = []

# ---------------- 1) persona-scope ----------------
p1 = os.path.join(MOD, 'persona-scope', 'index.mjs')
backup(p1)
s = rd(p1)

old_const = "  const SAMPLE_OF = { ay: '阿yan3', dafeiyu: 'Candies5s' }"
new_const = """  // 人格 → 音色 的默认映射。以后加人格/换音色只改 config.json 里的
  // ext['persona-scope'].voiceMap，不用动代码（也能用 /voice-map 接口改）
  const DEFAULT_VOICE_MAP = { ay: '阿yan3', dafeiyu: 'Candies5s' }

  function voiceMap() {
    try {
      const cfg = api.config() || {}
      const box = (cfg.ext && cfg.ext['persona-scope']) || {}
      const m = box.voiceMap
      if (m && typeof m === 'object') return { ...DEFAULT_VOICE_MAP, ...m }
    } catch (e) {}
    return { ...DEFAULT_VOICE_MAP }
  }

  /** 某个人格该用哪个音色样本 */
  function voiceOf(personaId) {
    const m = voiceMap()
    return m[personaId] || m[DEFAULT_PERSONA] || 'Candies5s'
  }"""
if old_const in s:
    s = s.replace(old_const, new_const)
    report.append('persona-scope: 映射已改为配置驱动')
else:
    # 常量可能已经被改过，按正则兜底
    s2 = re.sub(r"  const SAMPLE_OF = \{[^}]*\}", new_const, s, count=1)
    if s2 != s:
        s = s2
        report.append('persona-scope: 映射已改为配置驱动(正则)')
    else:
        report.append('!! persona-scope: 没找到 SAMPLE_OF 定义')

s = s.replace('SAMPLE_OF[DEFAULT_PERSONA]', 'voiceOf(DEFAULT_PERSONA)')
s = s.replace('SAMPLE_OF[personaNow()]', 'voiceOf(personaNow())')
s = s.replace('SAMPLE_OF[p]', 'voiceOf(p)')
if 'SAMPLE_OF' in s:
    report.append('!! persona-scope: 仍有 SAMPLE_OF 残留')

# 加 /voice-map 接口
route = """  // ---------- 人格 ↔ 音色 映射接口（可读可改） ----------
  api.route('/voice-map', async (req) => {
    const method = String((req && req.method) || 'GET').toUpperCase()
    if (method === 'POST') {
      try {
        const body = await api.core.http.body(req)
        const patch = (body && (body.map || body.set)) || null
        if (!patch || typeof patch !== 'object') return { ok: false, message: '需要 {map:{"人格id":"音色名"}}' }
        const next = { ...voiceMap(), ...patch }
        const cfg = api.config() || {}
        const ext = { ...(cfg.ext || {}) }
        ext['persona-scope'] = { ...(ext['persona-scope'] || {}), voiceMap: next }
        api.setConfig({ ext })
        lastSample = ''
        log.info('人格隔离：音色映射已更新 ' + JSON.stringify(next))
        return { ok: true, map: voiceMap() }
      } catch (e) {
        return { ok: false, message: String((e && e.message) || e) }
      }
    }
    return {
      ok: true,
      map: voiceMap(),
      defaults: DEFAULT_VOICE_MAP,
      personas: (api.core && api.core.personas && api.core.personas.list) ? api.core.personas.list() : [],
    }
  })

"""
anchor = "  // ---------- 防越狱：非主人试图篡改设定，直接拦截并接管 ----------"
if anchor in s:
    s = s.replace(anchor, route + anchor, 1)
    report.append('persona-scope: /voice-map 已加')
else:
    report.append('!! persona-scope: 找不到防越狱锚点，接口未插入')

# 导出 voiceOf / voiceMap
s = s.replace('return { sampleFor, setSample, personaNow }', 'return { sampleFor, setSample, personaNow, voiceOf, voiceMap }')
wr(p1, s)

# ---------------- 2) persona-switch ----------------
p2 = os.path.join(MOD, 'persona-switch', 'index.mjs')
backup(p2)
t = rd(p2)
old2 = "    const SAMPLE_OF = { ay: '阿yan', dafeiyu: 'Candies' }"
new2 = """    // 音色映射统一由 persona-scope 提供（配置驱动），这里不再自己维护一份
    function voiceOfPersona(id) {
      try {
        const ps = api.use('persona-scope')
        if (ps && typeof ps.voiceOf === 'function') return ps.voiceOf(id)
      } catch (e) {}
      return ''
    }"""
if old2 in t:
    t = t.replace(old2, new2)
    t = t.replace('const name = SAMPLE_OF[personaId]', 'const name = voiceOfPersona(personaId)')
    report.append('persona-switch: 改为向 persona-scope 取音色')
    if 'SAMPLE_OF' in t:
        report.append('!! persona-switch: 仍有 SAMPLE_OF 残留')
    wr(p2, t)
else:
    report.append('!! persona-switch: 没找到自己的 SAMPLE_OF 定义')

print('\n'.join(report))
print('备份目录:', BK)
