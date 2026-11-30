# 机器人语音完整性：voiceOneSentence / voiceMaxChars 直接读配置（绕开设置缓存）
import os, json, shutil, time, urllib.request

HOME = os.path.expanduser('~')
AB = os.path.join(HOME, '.dsh', 'plugins-data', 'aurabot')
RB = os.path.join(AB, 'modules', 'robot', 'index.mjs')
BK = r'D:\Aurabot\work\backup\2026-11-06'
os.makedirs(BK, exist_ok=True)
shutil.copy2(RB, os.path.join(BK, 'robot-index-before-fullvoice.mjs'))

s = open(RB, encoding='utf-8').read()
log = []

anchor = "    async function synth(text, explicitSample) {"
helper = """    /** 直接读配置里的 robot 设置（api.settings() 有缓存，改文件后不刷新） */
    function robotCfg(key, dflt) {
      try {
        const f = path.join(process.env.USERPROFILE || '', '.dsh', 'plugins-data', 'aurabot', 'config.json')
        const c = JSON.parse(fs.readFileSync(f, 'utf8'))
        const v = (c.ext && c.ext.robot) ? c.ext.robot[key] : undefined
        return v === undefined || v === null || v === '' ? dflt : v
      } catch { return dflt }
    }

"""
if anchor in s and 'function robotCfg' not in s:
    s = s.replace(anchor, helper + anchor, 1)
    log.append('加了 robotCfg')

old = "      const spoken = clip(text, Number(api.settings().voiceMaxChars) || 120, api.settings().voiceOneSentence !== false)"
new = "      const spoken = clip(text, Number(robotCfg('voiceMaxChars', 160)) || 160, robotCfg('voiceOneSentence', false) !== false ? false : false)"
# 明确：默认整段念（不再只念第一句）
new = "      const spoken = clip(text, Number(robotCfg('voiceMaxChars', 160)) || 160, robotCfg('voiceOneSentence', false) === true)"
if old in s:
    s = s.replace(old, new)
    log.append('clip 改为按配置（默认整段念）')
else:
    log.append('!! clip 那行没匹配')

open(RB, 'w', encoding='utf-8', newline='').write(s)

# 配置：整段念 + 160 字
p = os.path.join(AB, 'config.json')
c = json.load(open(p, encoding='utf-8'))
r = c.setdefault('ext', {}).setdefault('robot', {})
r['voiceOneSentence'] = False
r['voiceMaxChars'] = 160
json.dump(c, open(p, 'w', encoding='utf-8', newline=''), ensure_ascii=False, indent=2)
log.append('config: voiceOneSentence=False, voiceMaxChars=160')

# 部署 + 重载
shutil.copy2(RB, os.path.join(AB, 'modules', 'robot', 'index.mjs'))
shutil.rmtree(os.path.join(AB, 'modules', 'robot', '.aurabot-cache'), ignore_errors=True)
req = urllib.request.Request('http://127.0.0.1:50092/aurabot/api/modules/reload?id=robot', method='POST')
urllib.request.urlopen(req, timeout=20).read()
time.sleep(5)

print('\n'.join(log))
print(json.dumps(json.loads(urllib.request.urlopen('http://127.0.0.1:50092/aurabot/api/ext/robot/', timeout=10).read().decode()), ensure_ascii=False))
