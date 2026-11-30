const FAST_CMDS = [
  { re: /开灯|打开灯|把灯打开|开个灯|灯打开|亮起来/, group: 'lampOn', mcp: ['self.lamp.turn_on', {}] },
  { re: /关灯|把灯关掉|灯关掉|关个灯|关了灯|灯关一下/, group: 'lampOff', mcp: ['self.lamp.turn_off', {}] },
  { re: /暗色|深色|黑暗模式|夜间模式|夜間模式/, group: 'dark', mcp: ['self.screen.set_theme', { theme: 'dark' }] },
  { re: /亮色|浅色|白天模式/, group: 'light', mcp: ['self.screen.set_theme', { theme: 'light' }] },
  { re: /休眠|睡吧|睡觉|睡一觉|退下|休息吧|不聊了|再见|拜拜|晚安/, group: 'sleep', sleep: true },
]
function parseFastCmd(t) { for (const r of FAST_CMDS) if (r.re.test(String(t||''))) return r; return null }
for (const s of ['开灯','把灯关掉','换成暗色','白天模式','睡吧','再见','前进','我今天买了苹果']) {
  const f = parseFastCmd(s); console.log(s, '->', f ? f.group + (f.sleep ? '(休眠)' : '') : null)
}