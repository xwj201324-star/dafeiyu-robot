import os, json, base64, subprocess, tempfile, urllib.request
import wave
import numpy as np

FF = r'D:\Aurabot\rvc\bin\ffmpeg.exe'
SRC = r'C:\Users\Ayan\Desktop\Ayan新.mp4'
TMP = tempfile.gettempdir()
FULL = os.path.join(TMP, 'ayan_new_full.wav')
OUT = os.path.join(TMP, 'ayan2.wav')

# 1) 抽音频 → 16k 单声道
subprocess.run([FF, '-hide_banner', '-loglevel', 'error', '-y', '-i', SRC,
                '-vn', '-ac', '1', '-ar', '16000', '-f', 'wav', FULL], check=True)

w = wave.open(FULL, 'rb')
x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64)
sr = w.getframerate()
w.close()
dur = len(x) / sr
print(f'时长 {dur:.2f}s  采样率 {sr}  峰值 {np.abs(x).max():.0f}')

# 2) 0.25s 帧能量
hop = int(sr * 0.25)
frames = len(x) // hop
rms = np.array([np.sqrt((x[i*hop:(i+1)*hop] ** 2).mean()) for i in range(frames)])

# 3) 找最佳 14 秒窗口（56 帧）：语音帧占比高、静音不过多也不过少
WIN = int(14 / 0.25)
best, best_score = None, -1e9
for s in range(0, frames - WIN + 1):
    seg = rms[s:s+WIN]
    voiced = float((seg > seg.max() * 0.12).mean())
    silent = 1 - voiced
    clip = float((np.abs(x[s*hop:(s+WIN)*hop]) > 32000).mean())
    score = voiced - abs(silent - 0.22) * 1.5 - clip * 20
    if score > best_score:
        best_score, best = score, s

start = best * 0.25
seg = rms[best:best+WIN]
print(f'选定窗口 {start:.2f}s ~ {start+14:.2f}s  语音帧 {float((seg > seg.max()*0.12).mean()):.0%}  评分 {best_score:.2f}')

# 4) 切出来
subprocess.run([FF, '-hide_banner', '-loglevel', 'error', '-y', '-ss', f'{start:.2f}', '-t', '14',
                '-i', FULL, '-ac', '1', '-ar', '16000', '-f', 'wav', OUT], check=True)
size = os.path.getsize(OUT)
print(f'切好 {OUT}  {size/1024:.0f}KB')

# 5) 上传成新样本
data = 'data:audio/wav;base64,' + base64.b64encode(open(OUT, 'rb').read()).decode()
body = json.dumps({'name': '阿yan2', 'data': data}).encode()
req = urllib.request.Request('http://127.0.0.1:63754/aurabot/api/ext/tts-api/voices',
                             data=body, headers={'Content-Type': 'application/json'})
r = json.loads(urllib.request.urlopen(req, timeout=60).read().decode())
print('上传结果:', json.dumps(r.get('voice'), ensure_ascii=False))
