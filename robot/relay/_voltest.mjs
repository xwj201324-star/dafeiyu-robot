const CN_NUM = { 零:0,一:1,二:2,两:2,三:3,四:4,五:5,六:6,七:7,八:8,九:9 }
function toNum(s) {
  const str = String(s || '')
  if (/^\d+$/.test(str)) return Number(str)
  if (str === '一百' || str === '百') return 100
  const m = str.match(/^([一二两三四五六七八九])?十([一二三四五六七八九])?$/)
  if (m) return (m[1] ? CN_NUM[m[1]] : 1) * 10 + (m[2] ? CN_NUM[m[2]] : 0)
  if (str.length === 1 && CN_NUM[str] !== undefined) return CN_NUM[str]
  return NaN
}
const NUMTOK = '(\\d{1,3}|[零一二两三四五六七八九十百]{1,4})(?!点|下|会儿|会儿)'
const NOTNUM = '[^\\d零一二两三四五六七八九十百]{0,6}'
const RULES = [
  { re: new RegExp('(?:音量|声音)' + NOTNUM + NUMTOK), type: 'num' },
  { re: new RegExp(NUMTOK + NOTNUM + '(?:音量|声音)'), type: 'num' },
]
function parse(t) {
  for (const r of RULES) {
    const m = t.match(r.re)
    if (m) { const v = toNum(m[1]); if (Number.isFinite(v) && v >= 0 && v <= 100) return v }
  }
  return null
}
for (const s of ['把音量调到15','把音量调到十五','音量调到二十','音量调到一百','把音量调大一点','音量调到三十']) {
  console.log(JSON.stringify(s), '->', parse(s))
}