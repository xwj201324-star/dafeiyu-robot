import os, re
p = os.path.join(os.path.expanduser('~'), '.dsh', 'plugins-data', 'aurabot', 'modules', 'persona-scope', 'index.mjs')
s = open(p, encoding='utf-8').read()
if not re.search(r"^import fs ", s, re.M):
    s = s.replace("import path from 'node:path'", "import fs from 'node:fs'\nimport path from 'node:path'", 1)
    open(p, 'w', encoding='utf-8', newline='').write(s)
    print('已补 import fs')
else:
    print('import fs 已存在')
print(' | '.join([l for l in s.splitlines() if l.startswith('import')]))
