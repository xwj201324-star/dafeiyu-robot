# 让她"不那么笨"：机器人会话加对话历史 + 时间上下文 + 放宽回答长度
import os, shutil

p = os.path.join(os.path.expanduser('~'), '.dsh', 'plugins-data', 'aurabot', 'modules', 'robot', 'index.mjs')
shutil.copy2(p, r'D:\Aurabot\work\esp32\robot-index.before-history.mjs')
s = open(p, encoding='utf-8').read()

# 1) 加入会话历史存储
helper = '''
    // ---- 机器人会话历史：让她记得刚才聊了什么（默认只记最近 8 条） ----
    const HISTORY = []
    const HISTORY_MAX = 8
    function pushHistory(role, text) {
      HISTORY.push({ role, text: String(text || '').slice(0, 300) })
      while (HISTORY.length > HISTORY_MAX) HISTORY.shift()
    }
    function historyText() {
      if (!HISTORY.length) return ''
      return '【刚才的对话，按时间顺序】\\n' + HISTORY.map((h) => (h.role === 'user' ? '主人：' : '你：') + h.text).join('\\n')
    }
'''
anchor = "    /** 和 QQ 那边保持一致：篡改设定的句式一律拦下 */"
if 'HISTORY_MAX' not in s and anchor in s:
    s = s.replace(anchor, helper + '\n' + anchor, 1)
    print('加入历史存储')

# 2) 组 prompt：历史 + 时间
old = """      const pre = api.settings().shortStyle !== false ? String(api.settings().stylePrefix || '') : ''
      const prompt = pre ? pre + '\\n' + input : input"""
new = """      const pre = api.settings().shortStyle !== false ? String(api.settings().stylePrefix || '') : ''
      const now = new Date()
      const timeLine = `【现在】${now.getFullYear()}-${now.getMonth() + 1}-${now.getDate()} ${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}（星期${'日一二三四五六'[now.getDay()]}）`
      const hist = historyText()
      const prompt = [pre, hist, timeLine, '主人刚刚说：' + input].filter(Boolean).join('\\n')"""
if old in s:
    s = s.replace(old, new, 1)
    print('prompt 加历史+时间')
else:
    print('!! prompt 片段没匹配')

# 3) 回复后记入历史
old2 = """      out.totalMs = Date.now() - t0
      log.info(`robot:"""
new2 = """      out.totalMs = Date.now() - t0
      pushHistory('user', input)
      pushHistory('assistant', reply)
      log.info(`robot:"""
if old2 in s:
    s = s.replace(old2, new2, 1)
    print('回复后记历史')
else:
    print('!! 记历史片段没匹配')

open(p, 'w', encoding='utf-8', newline='').write(s)
