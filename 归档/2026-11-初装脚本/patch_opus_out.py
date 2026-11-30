# 用 ffmpeg 编码 Opus 替代 opusscript 的编码（opusscript 编码会失真/放大）
import os, re, shutil

p = os.path.join(os.path.expanduser('~'), '.dsh', '..', 'Desktop', '大肥鱼', 'robot', 'relay', 'xiaozhi-server.mjs')
p = os.path.abspath(p)
bk = r'D:\Aurabot\work\esp32\xiaozhi-server.mjs.bak'
shutil.copy2(p, bk)
s = open(p, encoding='utf-8').read()

# 1) 新增：mp3 → Opus 包（用 ffmpeg + 极简 Ogg 解析）
helper = '''
/** mp3 → Opus 包数组（用 ffmpeg 编码，避免 opusscript 编码失真） */
async function mp3ToOpusPackets(mp3Path) {
  const ogg = path.join(WORK, 'tts-' + Date.now() + '.ogg')
  await run(FFMPEG, ['-hide_banner', '-loglevel', 'error', '-y', '-i', mp3Path,
    '-ac', '1', '-ar', '16000', '-c:a', 'libopus', '-b:a', '24k', '-frame_duration', '60', ogg], 120000)
  const buf = fs.readFileSync(ogg)
  try { fs.unlinkSync(ogg) } catch {}
  const packets = []
  let cur = []
  let pos = 0
  while (pos + 27 <= buf.length) {
    if (buf.toString('ascii', pos, pos + 4) !== 'OggS') { pos++; continue }
    const segCount = buf[pos + 26]
    let q = pos + 27
    const segs = []
    for (let i = 0; i < segCount; i++) segs.push(buf[q + i])
    q += segCount
    const payloadLen = segs.reduce((a, b) => a + b, 0)
    const payload = buf.subarray(q, q + payloadLen)
    let off = 0
    for (const sg of segs) {
      cur.push(payload.subarray(off, off + sg))
      off += sg
      if (sg < 255) { packets.push(Buffer.concat(cur)); cur = [] }
    }
    pos = q + payloadLen
  }
  return packets.filter((x) => !(x.length >= 8 && x.toString('ascii', 0, 8) === 'OpusHead')
    && !(x.length >= 8 && x.toString('ascii', 0, 8) === 'OpusTags'))
}
'''

if 'function mp3ToOpusPackets' not in s:
    s = s.replace('async function askDsh(wavBuf) {', helper + '\nasync function askDsh(wavBuf) {', 1)

# 2) 下行改成用这些包发送
old = """        const pcmOut = await mp3ToPcm16(r.voiceFile)
        for (let off = 0; off + SAMPLES_PER_FRAME * 2 <= pcmOut.length; off += SAMPLES_PER_FRAME * 2) {
          const frame = new Int16Array(SAMPLES_PER_FRAME)
          for (let i = 0; i < SAMPLES_PER_FRAME; i++) { frame[i] = Math.round(pcmOut.readInt16LE(off + i * 2) * 0.6) }
          const opus = encoder.encode(frame, SAMPLES_PER_FRAME)
          if (opus && opus.length) ws.send(Buffer.from(opus))
          await new Promise((r2) => setTimeout(r2, 8))
        }"""
new = """        const packets = await mp3ToOpusPackets(r.voiceFile)
        log('TTS 包数', packets.length)
        for (const pk of packets) {
          if (pk && pk.length) ws.send(pk)
          await new Promise((r2) => setTimeout(r2, 55))
        }"""
if old in s:
    s = s.replace(old, new)
    print('下行已改为 ffmpeg 编码')
else:
    print('!! 下行代码没匹配到')

open(p, 'w', encoding='utf-8', newline='').write(s)
print('备份:', bk)
