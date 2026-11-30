import wave, sys, numpy as np
def rep(p, label):
    try:
        w = wave.open(p, 'rb')
    except Exception as e:
        print(f'{label}: 打不开 {e}'); return
    ch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
    raw = w.readframes(n); w.close()
    dt = np.int16 if sw == 2 else np.uint8
    x = np.frombuffer(raw, dtype=dt).astype(np.float64)
    if ch > 1: x = x.reshape(-1, ch).mean(axis=1)
    if sw == 1: x = (x - 128) * 256
    dur = n / sr
    rms = np.sqrt(np.convolve(x**2, np.ones(400)/400, 'same'))
    thr = np.percentile(rms, 20)
    silent = float((rms < max(thr, 1e-6)).mean())
    peak = float(np.abs(x).max())
    zcr = float((np.diff(np.signbit(x)) != 0).mean())
    print(f'{label}: {dur:.2f}s {sr}Hz ch{ch} 静音占比={silent:.0%} 峰值={peak:.0f} 过零率={zcr:.3f}')

rep(r'C:\Users\Ayan\.dsh\plugins-data\aurabot\modules-data\tts-api\voices\v_4f596f65.wav', 'Candies样本')
rep(r'C:\Users\Ayan\.dsh\plugins-data\aurabot\modules-data\tts-api\voices\v_f133bba3.wav', '阿yan样本')
