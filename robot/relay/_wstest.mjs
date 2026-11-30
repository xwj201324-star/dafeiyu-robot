import { createRequire } from "node:module"
const r = createRequire("D:\\Aurabot\\work\\esp32\\nodedeps\\index.js")
const WebSocket = r("ws")
const ws = new WebSocket("ws://127.0.0.1:8765/xiaozhi/v1/")
ws.on("open", () => { console.log("本机 WS 握手成功"); ws.close(); process.exit(0) })
ws.on("error", (e) => { console.log("本机 WS 失败:", e.message); process.exit(1) })
setTimeout(() => { console.log("5 秒无响应"); process.exit(2) }, 5000)