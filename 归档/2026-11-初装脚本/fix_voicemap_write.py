# 修两处：1) voice-map 写入改成深合并，别把 ext 下别的模块冲掉；2) robot 音色改回 persona:ay
import os, json

HOME = os.path.expanduser('~')
AB = os.path.join(HOME, '.dsh', 'plugins-data', 'aurabot')
p1 = os.path.join(AB, 'modules', 'persona-scope', 'index.mjs')

s = open(p1, encoding='utf-8').read()
old = """        const next = { ...voiceMap(), ...patch }
        const cfg = api.config() || {}
        const ext = { ...(cfg.ext || {}) }
        ext['persona-scope'] = { ...(ext['persona-scope'] || {}), voiceMap: next }
        api.setConfig({ ext })"""
new = """        const next = { ...voiceMap(), ...patch }
        // 只写自己这一格：setConfig 是深合并，别把 ext 下别的模块（robot 等）冲掉
        api.setConfig({ ext: { 'persona-scope': { voiceMap: next } } })"""
if old in s:
    s = s.replace(old, new)
    open(p1, 'w', encoding='utf-8', newline='').write(s)
    print('persona-scope: voice-map 写入已改成深合并')
else:
    print('!! 没找到 voice-map 写入片段')

p2 = os.path.join(AB, 'config.json')
c = json.load(open(p2, encoding='utf-8'))
c.setdefault('ext', {}).setdefault('robot', {})['voiceSample'] = 'persona:ay'
json.dump(c, open(p2, 'w', encoding='utf-8', newline=''), ensure_ascii=False, indent=2)
print('config: ext.robot.voiceSample =', c['ext']['robot']['voiceSample'])
print('config: ext.persona-scope.voiceMap =', c['ext'].get('persona-scope', {}).get('voiceMap'))
