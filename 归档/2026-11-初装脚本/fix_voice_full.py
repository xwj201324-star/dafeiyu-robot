# 机器人语音别只念第一句（完整念，但有 120 字上限）
import os, json

p = os.path.join(os.path.expanduser('~'), '.dsh', 'plugins-data', 'aurabot', 'config.json')
c = json.load(open(p, encoding='utf-8'))
r = c.setdefault('ext', {}).setdefault('robot', {})
r['voiceOneSentence'] = False
r['voiceMaxChars'] = 160
json.dump(c, open(p, 'w', encoding='utf-8', newline=''), ensure_ascii=False, indent=2)
print('voiceOneSentence =', r['voiceOneSentence'], '| voiceMaxChars =', r['voiceMaxChars'])
