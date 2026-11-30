# 把"人格↔音色映射"改成独立文件存储（不再写 config.json，避免冲掉别的模块设置）
import os, re, json, urllib.request

HOME = os.path.expanduser('~')
AB = os.path.join(HOME, '.dsh', 'plugins-data', 'aurabot')
PS = os.path.join(AB, 'modules', 'persona-scope', 'index.mjs')
RB = os.path.join(AB, 'modules', 'robot', 'index.mjs')
MAP = {'ay': '阿yan3', 'dafeiyu': 'Candies5s'}
MAPFILE = os.path.join(AB, 'modules-data', 'persona-scope', 'voice-map.json')
log = []

# 1) persona-scope：voiceMap 改读文件，并加 saveVoiceMap
s = open(PS, encoding='utf-8').read()

old_vm = """  function voiceMap() {
    try {
      const cfg = api.config() || {}
      const box = (cfg.ext && cfg.ext['persona-scope']) || {}
      const m = box.voiceMap
      if (m && typeof m === 'object') return { ...DEFAULT_VOICE_MAP, ...m }
    } catch (e) {}
    return { ...DEFAULT_VOICE_MAP }
  }"""
new_vm = """  function voiceMapFile() {
    return path.join(api.dataDir(), 'voice-map.json')
  }

  /** 映射存在独立文件里，不碰 config.json，免得冲掉别的模块设置 */
  function voiceMap() {
    try {
      const m = JSON.parse(fs.readFileSync(voiceMapFile(), 'utf8'))
      if (m && typeof m === 'object') return { ...DEFAULT_VOICE_MAP, ...m }
    } catch (e) {}
    return { ...DEFAULT_VOICE_MAP }
  }

  function saveVoiceMap(map) {
    try {
      fs.mkdirSync(api.dataDir(), { recursive: true })
      fs.writeFileSync(voiceMapFile(), JSON.stringify(map, null, 2), 'utf8')
      return true
    } catch (e) {
      log.warn('人格隔离：写音色映射失败 ' + e.message)
      return false
    }
  }"""
if old_vm in s:
    s = s.replace(old_vm, new_vm)
    log.append('persona-scope: voiceMap 改为文件存储')
else:
    log.append('!! persona-scope: 没找到 voiceMap 函数体')

old_set = """        // 只写自己这一格：setConfig 是深合并，别把 ext 下别的模块（robot 等）冲掉
        api.setConfig({ ext: { 'persona-scope': { voiceMap: next } } })"""
new_set = """        if (!saveVoiceMap(next)) return { ok: false, message: '写映射失败' }"""
if old_set in s:
    s = s.replace(old_set, new_set)
    log.append('persona-scope: 写入通道改为写文件')
else:
    log.append('!! persona-scope: 没找到 setConfig 那一行')

# 确认有 fs / path / log
if "from 'node:fs'" not in s and "from 'fs'" not in s:
    first_import = s.index('import')
    s = s[:first_import] + "import fs from 'node:fs'\nimport path from 'node:path'\n" + s[first_import:]
    log.append('persona-scope: 补了 fs/path 导入')
else:
    if 'path from' not in s:
        first_import = s.index('import')
        s = s[:first_import] + "import path from 'node:path'\n" + s[first_import:]
        log.append('persona-scope: 补了 path 导入')
open(PS, 'w', encoding='utf-8', newline='').write(s)

# 2) robot：personaVoiceOf 优先读同一个文件
r = open(RB, encoding='utf-8').read()
anchor = """    function personaVoiceOf(id) {
      try {
        const ps = api.use('persona-scope')
        if (ps && typeof ps.voiceOf === 'function') return ps.voiceOf(id)
      } catch { /* ignore */ }
      try {"""
new_anchor = """    function personaVoiceOf(id) {
      try {
        const ps = api.use('persona-scope')
        if (ps && typeof ps.voiceOf === 'function') return ps.voiceOf(id)
      } catch { /* ignore */ }
      try {
        const fm = path.join(process.env.USERPROFILE || '', '.dsh', 'plugins-data', 'aurabot', 'modules-data', 'persona-scope', 'voice-map.json')
        const fmMap = JSON.parse(fs.readFileSync(fm, 'utf8'))
        const fmName = fmMap[id] || fmMap.dafeiyu
        if (fmName) return fmName
      } catch { /* ignore */ }
      try {"""
if anchor in r:
    r = r.replace(anchor, new_anchor)
    open(RB, 'w', encoding='utf-8', newline='').write(r)
    log.append('robot: personaVoiceOf 增加文件读取')
else:
    log.append('!! robot: 没找到 personaVoiceOf 开头')

# 3) 写映射文件 + 修 config（robot 音色、旧映射）
os.makedirs(os.path.dirname(MAPFILE), exist_ok=True)
json.dump(MAP, open(MAPFILE, 'w', encoding='utf-8', newline=''), ensure_ascii=False, indent=2)
log.append('已写入 voice-map.json: ' + json.dumps(MAP, ensure_ascii=False))

cfg_path = os.path.join(AB, 'config.json')
c = json.load(open(cfg_path, encoding='utf-8'))
c.setdefault('ext', {}).setdefault('robot', {})['voiceSample'] = 'persona:ay'
c['ext'].setdefault('persona-scope', {})['voiceMap'] = dict(MAP)
json.dump(c, open(cfg_path, 'w', encoding='utf-8', newline=''), ensure_ascii=False, indent=2)
log.append('config: robot.voiceSample=persona:ay, persona-scope.voiceMap 已修正')

print('\n'.join(log))
