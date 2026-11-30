import os, json
p = os.path.join(os.path.expanduser('~'), '.dsh', 'plugins-data', 'aurabot', 'config.json')
c = json.load(open(p, encoding='utf-8'))
c.setdefault('song', {})['timeoutSec'] = 180
json.dump(c, open(p, 'w', encoding='utf-8', newline=''), ensure_ascii=False, indent=2)
print('song.timeoutSec =', c['song']['timeoutSec'])
