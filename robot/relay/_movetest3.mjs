const MOVE_RULES = [
  { re: /停下|停住|别动|停止|站住|不用动|别走了|别跑了|停一?下/, direction: 'stop' },
  { re: /前进|前進|往前|往前去|向前|往前走|走过来|走近|朝前|朝前走|向前走/, direction: 'forward' },
  { re: /后退|後退|往后|往後|向后|向後|往回|退后|退後|退一步|往后退|往後退|倒车|倒車|倒退|退回去/, direction: 'backward' },
  { re: /左转|左轉|往左|向左|左拐|朝左|靠左|左移|往左边|左邊走|左边走/, direction: 'left' },
  { re: /右转|右轉|往右|向右|右拐|朝右|靠右|右移|往右边|右邊走|右边走/, direction: 'right' },
]
function parseMoveCmd(text) {
  const t = String(text || '')
  if (!t) return null
  for (const r of MOVE_RULES) if (r.re.test(t)) return { direction: r.direction }
  const s = t.replace(/[，。,.\s！!？?]/g, '')
  if (s.length <= 8) {
    if (/^(退|倒退|往回|往后|往後|往后退|退回去|退一?点|退一步)/.test(s)) return { direction: 'backward' }
    if (/^(停|站住|站好|别动|停下)/.test(s)) return { direction: 'stop' }
    if (/^左(转|走|移|拐|一?点)/.test(s)) return { direction: 'left' }
    if (/^右(转|走|移|拐|一?点)/.test(s)) return { direction: 'right' }
    if (/^(往前|前(进|走|移|一?点)|走(一?点|两步|吧))/.test(s)) return { direction: 'forward' }
  }
  return null
}
const cases = [
  '往後','退一点','退回去','走两步','前一点点','左一点点','右一点','站好','别动','停下来',
  '然后呢','走后门','左边有个杯子','我左边有个人','今天好热','进来','来了','走走','前面','右边'
]
for (const s of cases) { const r = parseMoveCmd(s); console.log((r ? '✅' : '  ') + ' ' + s + ' -> ' + (r ? r.direction : 'null')) }