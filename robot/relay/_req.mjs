import { createRequire } from "node:module"
const r = createRequire("D:\\Aurabot\\work\\esp32\\nodedeps\\index.js")
for (const m of ["ws", "opusscript"]) {
  try { const x = r(m); console.log(m, "OK", typeof x) } catch (e) { console.log(m, "失败", e.message) }
}