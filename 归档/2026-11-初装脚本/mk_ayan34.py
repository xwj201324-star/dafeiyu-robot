import os, json, base64, subprocess, tempfile, urllib.request, time

FF = r'D:\Aurabot\rvc\bin\ffmpeg.exe'
SRC = r'C:\Users\Ayan\Desktop\Ayan新.mp4'
TMP = tempfile.gettempdir()

def make(name, start, dur, af):
    out = os.path.join(TMP, name + '.wav')
    subprocess.run([FF, '-hide_banner', '-loglevel', 'error', '-y',
                    '-ss', f'{start:.2f}', '-t', f'{dur:.2f}', '-i', SRC,
                    '-vn', '-ac', '1', '-ar', '16000', '-af', af, '-f', 'wav', out], check=True)
    return out

def upload(name, path):
    data = 'data:audio/wav;base64,' + base64.b64encode(open(path, 'rb').read()).decode()
    body = json.dumps({'name': name, 'data': data}).encode()
    req = urllib.request.Request('http://127.0.0.1:63754/aurabot/api/ext/tts-api/voices',
                                 data=body, headers={'Content-Type': 'application/json'})
    return json.loads(urllib.request.urlopen(req, timeout=60).read().decode()).get('voice')

def say(sample, text='宝宝，我在这儿呢，今天过得怎么样呀。'):
    url = 'http://127.0.0.1:63754/aurabot/api/ext/robot/say?sample=' + urllib.parse.quote(sample) + '&text=' + urllib.parse.quote(text)
    return json.loads(urllib.request.urlopen(url, timeout=240).read().decode())

import urllib.parse

AF = 'highpass=f=85,loudnorm=I=-15:TP=-1.5:LRA=11'

# 阿yan3：同 14 秒窗口 + 响度归一
p3 = make('ayan3', 13.0, 14, AF)
v3 = upload('阿yan3', p3)
print('阿yan3', v3['id'], round(v3['bytes']/1024), 'KB')

# 阿yan4：更长 24 秒 + 响度归一（更多信息可能更稳）
p4 = make('ayan4', 7.0, 24, AF)
v4 = upload('阿yan4', p4)
print('阿yan4', v4['id'], round(v4['bytes']/1024), 'KB')

for name in ['阿yan3', '阿yan4']:
    try:
        r = say(name)
        f = (r.get('voiceFile') or '').replace('\\', '/').split('/')[-1]
        print(f'{name} 合成 → sample={r.get("sampleName")} file={f} bytes={r.get("bytes")} ms={r.get("ttsMs")}')
    except Exception as e:
        print(f'{name} 合成失败: {e}')
    time.sleep(2)
