# 给 QQ 加"大白话切人格"（只有主人能用），并让它真的生效后才回话
import os, re

p = os.path.join(os.path.expanduser('~'), '.dsh', 'plugins-data', 'aurabot', 'modules', 'persona-scope', 'index.mjs')
s = open(p, encoding='utf-8').read()

anchor = "  // ---------- 防越狱：非主人试图篡改设定，直接拦截并接管 ----------"
block = """  // ---------- 主人用大白话切人格也认（"切成人格AY" / "换回大肥鱼"） ----------
  api.on('message', async (msg) => {
    try {
      if (!msg || !msg.userId) return
      if (!isOwner(msg.userId)) return
      const text = String(msg.text || '').trim()
      if (!text || text.length > 26) return
      if (!/(人格|人设)/.test(text)) return
      if (!/(切|换|改|回)/.test(text)) return
      let target = ''
      if (/ay|阿yan|恋人/i.test(text)) target = 'ay'
      else if (/大肥鱼|默认|dafeiyu/i.test(text)) target = 'dafeiyu'
      if (!target) return
      const ps = api.use('persona-switch')
      if (!ps || typeof ps.switchTo !== 'function') return
      const r = await ps.switchTo(target)
      const nm = (r && r.name) || target
      log.info('人格隔离：大白话切人格 → ' + target)
      try { await api.reply(msg, '好，切到「' + nm + '」了。') } catch (e) {}
      return true
    } catch (e) {
      log.warn('人格隔离：大白话切人格出错 ' + ((e && e.message) || e))
      return
    }
  })

"""

if anchor in s and '大白话切人格' not in s:
    s = s.replace(anchor, block + anchor, 1)
    open(p, 'w', encoding='utf-8', newline='').write(s)
    print('已加入大白话切人格')
elif '大白话切人格' in s:
    print('已经加过了')
else:
    print('!! 找不到锚点')
