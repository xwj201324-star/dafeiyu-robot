const MOVE_RULES = [
  { re: /停下|停住|别动|停止|站住|不用动|别走了|别跑了|停一?下/, direction: 'stop' },
  { re: /前进|前進|往前|往前去|向前|往前走|走过来|走近|朝前|朝前走|向前走/, direction: 'forward' },
  { re: /后退|後退|往后|往後|向后|向後|往回|退后|退後|退一步|往后退|往後退|倒车|倒車|倒退|退回去/, direction: 'backward' },
  { re: /左转|左轉|往左|向左|左拐|朝左|靠左|左移|往左边|左邊走|左边走/, direction: 'left' },
  { re: /右转|右轉|往右|向右|右拐|朝右|靠右|右移|往右边|右邊走|右边走/, direction: 'right' },
]
function parse(t) { for (const r of MOVE_RULES) if (r.re.test(t)) return r.direction; return null }
for (const s of ['往前','往後','往后','后退','往左','向左','左转','往右','右拐','停下','我今天买了苹果']) {
  console.log(s, '->', parse(s))
}