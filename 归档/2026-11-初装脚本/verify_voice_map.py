import json, urllib.request, time, subprocess, os

B = 'http://127.0.0.1:49794'
AB = os.path.join(os.path.expanduser('~'), '.dsh', 'plugins-data', 'aurabot')
NODE = r'C:\Users\Ayan\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe'

def get(path):
    return json.loads(urllib.request.urlopen(B + path, timeout=20).read().decode())

def post(path, obj):
    req = urllib.request.Request(B + path, data=json.dumps(obj).encode('utf-8'),
                                 headers={'Content-Type': 'application/json; charset=utf-8'})
    return json.loads(urllib.request.urlopen(req, timeout=30).read().decode())

# 部署 robot 新代码 + 重载两个模块
import shutil
shutil.copy2(r'C:\Users\Ayan\Desktop\大肥鱼\robot\modules\robot\index.mjs', os.path.join(AB, 'modules', 'robot', 'index.mjs'))
for m in ('persona-scope', 'robot'):
    shutil.rmtree(os.path.join(AB, 'modules', m, '.aurabot-cache'), ignore_errors=True)
    post('/aurabot/api/modules/reload?id=' + m, {})
time.sleep(5)

print('voice-map :', json.dumps(get('/aurabot/api/ext/persona-scope/voice-map'), ensure_ascii=False))
print('robot     :', json.dumps(get('/aurabot/api/ext/robot/'), ensure_ascii=False))
print('owner     :', json.dumps(get('/aurabot/api/ext/persona-scope/scope/check?uid=110742894'), ensure_ascii=False)[:120])
print('other     :', json.dumps(get('/aurabot/api/ext/persona-scope/scope/check?uid=999999999'), ensure_ascii=False)[:120])

# 走 HTTP 改映射（中文用 UTF-8 发送，避免乱码），改回同值
print('patch map :', json.dumps(post('/aurabot/api/ext/persona-scope/voice-map', {'map': {'ay': '阿yan3'}}), ensure_ascii=False))
print('robot 再查:', json.dumps(get('/aurabot/api/ext/robot/'), ensure_ascii=False)[:160])
cfg = json.load(open(os.path.join(AB, 'config.json'), encoding='utf-8'))
print('robot 设置:', cfg['ext']['robot'].get('voiceSample'))
print('映射文件  :', open(os.path.join(AB, 'modules-data', 'persona-scope', 'voice-map.json'), encoding='utf-8').read().replace('\n', ' '))
