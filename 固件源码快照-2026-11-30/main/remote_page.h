#ifndef __REMOTE_PAGE_H__
#define __REMOTE_PAGE_H__

/*
 * 板载遥控页面（2026-12-02）
 *
 * 为什么有这个文件：控制台网页是电脑上的 app.py 发的，电脑一关机就打不开。
 * 但板子自己就有 HTTP 服务器（wifi_bridge），于是把"最小可用的一套遥控器"
 * 直接编进固件 —— 手机连同一个 WiFi，打开 http://<板子IP>/ 就能开车。
 *
 * 只做电脑关机时还成立的事：开车、看状态、调音量、回待机。
 * 不做：聊天（大脑在电脑上）、曲线图（要 ECharts，没必要塞进 flash）。
 *
 * 体积：约 5KB，占 app 分区 1.4MB 空闲的一点点。
 * 交互：**按住走、松手停**（比"点一下走 3 秒"好开得多）；
 *       另外监听页面失焦/切后台，自动补一个 stop —— 手机滑走了不能让它一直跑。
 */

static const char* kRemotePageHtml = R"HTMLPAGE(<!doctype html>
<html lang="zh"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<meta name="theme-color" content="#0b1220">
<title>大肥鱼 · 遥控</title>
<style>
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;background:#0b1220;color:#e6edf7;font:15px/1.5 -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif;
     padding:12px 12px 20px;user-select:none;-webkit-user-select:none;
     touch-action:manipulation;overscroll-behavior:none}
header{display:flex;align-items:center;gap:10px;margin-bottom:12px}
header b{font-size:19px;letter-spacing:2px}
#st{font-size:12px;color:#7ee0ff;margin-left:auto}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#2ee6a0;margin-right:5px;vertical-align:middle}
.pad{display:grid;grid-template-columns:repeat(3,1fr);grid-template-rows:repeat(3,74px);gap:9px;margin-bottom:14px;
     touch-action:none}
.pad button{border:1px solid #1e3a5f;background:#111c2e;color:#9fd8ff;font-size:24px;border-radius:14px;font-weight:600;
     touch-action:none}
.pad button:active,.pad button.on{background:#16324f;border-color:#2ee6a0;color:#2ee6a0}
.pad .up{grid-area:1/2}.pad .lf{grid-area:2/1}.pad .st{grid-area:2/2}.pad .rt{grid-area:2/3}.pad .dn{grid-area:3/2}
.pad .st{background:#3a1220;border-color:#7a2036;color:#ff9aa8;font-size:17px}
.pad .st:active{background:#5a1830;color:#fff}
.estop{width:100%;padding:16px;margin-bottom:14px;border-radius:14px;border:1px solid #7a2036;
       background:#3a1220;color:#ff9aa8;font-size:18px;font-weight:700;letter-spacing:2px;
       touch-action:manipulation}
.estop:active{background:#5a1830;color:#fff;border-color:#ff6b6b}
.row{display:flex;align-items:center;gap:10px;margin:10px 0;font-size:13px;color:#8fa8c8}
.row input{flex:1;accent-color:#2ee6a0;height:28px}
.row span{min-width:26px;text-align:right;color:#cfe4ff;font-variant-numeric:tabular-nums}
.ghost{width:100%;padding:12px;border-radius:12px;border:1px solid #1e3a5f;background:transparent;color:#9fd8ff;font-size:14px}
pre{margin:14px 0 0;padding:10px;border-radius:10px;background:#0d1727;border:1px solid #16273f;
    font-size:11px;line-height:1.55;color:#7f9ec4;white-space:pre-wrap;word-break:break-all}
.warn{color:#ffb4a2}
.tip{font-size:11px;color:#5f7a9c;margin:6px 2px 12px}
.tip.bad{color:#ff9aa8}
</style></head><body>
<header><b>大肥鱼</b><span id="st"><i class="dot"></i>连接中…</span></header>

<div class="pad">
  <button class="up" data-a="forward">▲</button>
  <button class="lf" data-a="left">◀</button>
  <button class="st" data-a="stop">停</button>
  <button class="rt" data-a="right">▶</button>
  <button class="dn" data-a="backward">▼</button>
</div>

<button class="estop" id="es">急停 STOP</button>

<div class="row">速度<input id="sp" type="range" min="20" max="100" step="5" value="75"><span id="spv">75</span></div>
<div class="row">转向<input id="tn" type="range" min="20" max="100" step="5" value="45"><span id="tnv">45</span></div>
<div class="row">音量<input id="vol" type="range" min="0" max="100" step="5" value="50"><span id="volv">--</span></div>
<div class="tip" id="tip">和控制台一致：单次 5 秒 · 超过 80% 有掉电风险</div>

<button class="ghost" id="sb">让它回待机</button>
<pre id="info">读取中…</pre>

<script>
var sp = document.getElementById('sp'), spv = document.getElementById('spv');
var tn = document.getElementById('tn'), tnv = document.getElementById('tnv');
var tip = document.getElementById('tip');
var vol = document.getElementById('vol'), volv = document.getElementById('volv');
var st = document.getElementById('st'), info = document.getElementById('info');
var holding = false, cur = '', tick = 0;

/* 和控制台一致的规则：转向用**自己那条滑条**的绝对值，不跟速度走。
   为什么转向要单独一条：原地转需要的扭矩是"绝对门槛"，跟着前进速度缩放时，
   速度调低后转向只剩百分之十几，扭矩不够就完全不动（11-30 踩过这个坑）。
   超过 80% 提示掉电风险（和控制台的 SPEED_MAX_SAFE 一致）。*/
var MAX_SAFE = 80;
function paintSafe() {
  spv.textContent = sp.value;
  tnv.textContent = tn.value;
  var bad = (+sp.value > MAX_SAFE) || (+tn.value > MAX_SAFE);
  tip.className = 'tip' + (bad ? ' bad' : '');
  tip.textContent = bad
    ? '⚠ 超过 ' + MAX_SAFE + '% 时电流过大，板子可能掉电重启'
    : '和控制台一致：单次 5 秒 · 超过 80% 有掉电风险';
}

function api(path, opt) {
  return fetch(path, opt || {cache: 'no-store'}).then(function (r) { return r.json(); });
}
function send(action) {
  var isTurn = (action === 'left' || action === 'right');
  var speed = isTurn ? tn.value : sp.value;
  cur = action;
  return api('/api/control?action=' + action + '&speed=' + speed + '&seconds=5');
}
function stopNow() {
  holding = false; cur = '';
  stopHoldTimer();
  document.querySelectorAll('.pad button').forEach(function (b) { b.classList.remove('on'); });
  return api('/api/control?action=stop&speed=0&seconds=1');
}

/* ── 按住走、松手停（不限时长）──────────────────────────────────
   [2026-12-02] 原来只在按下时发一条 seconds=5 的指令，按住超过 5 秒就自己停，
   用起来"走一会儿断一下"。现在改成**按住每 1.5 秒续发**，按住就一直走、松手才停。
   为什么不干脆把固件的时长上限删掉：**那个上限是最后一道保险** ——
   手机断网、浏览器崩、手指滑走了，续发一停，最后那条指令最多再跑 5 秒就自动停。
   删掉它就变成"页面一死，车一直跑"，比"走一会儿断一下"危险得多。 */
var holdTimer = null;
function startHold(a) {
  stopHoldTimer();
  cur = a;
  send(a).catch(offline);
  holdTimer = setInterval(function () { if (cur === a) send(a).catch(offline); }, 1500);
}
function stopHoldTimer() {
  if (holdTimer) { clearInterval(holdTimer); holdTimer = null; }
}
document.querySelectorAll('.pad button').forEach(function (b) {
  var a = b.dataset.a;
  if (a === 'stop') { b.onclick = function () { stopNow(); }; return; }
  b.addEventListener('pointerdown', function (e) {
    e.preventDefault(); b.classList.add('on'); holding = true; startHold(a);
  });
  b.addEventListener('pointerup', function () { if (a !== 'stop') stopNow(); });
  b.addEventListener('pointerleave', function () { if (holding) stopNow(); });
  b.addEventListener('pointercancel', function () { stopNow(); });
});
document.getElementById('es').onclick = function () { stopNow(); };
window.addEventListener('blur', function () { if (holding) stopNow(); });
document.addEventListener('visibilitychange', function () { if (document.hidden && holding) stopNow(); });

sp.oninput = function () { spv.textContent = sp.value; paintSafe(); };
tn.oninput = function () { tnv.textContent = tn.value; paintSafe(); };
paintSafe();
vol.onchange = function () {
  volv.textContent = '…';
  api('/api/volume?value=' + vol.value).then(function (r) {
    volv.textContent = r.ok ? vol.value : '失败';
  }).catch(offline);
};

document.getElementById('sb').onclick = function () { api('/api/standby').catch(offline); };

function offline() { st.innerHTML = '<i class="dot" style="background:#ff6b6b"></i>连不上板子'; }

/* ── 每秒刷一次状态 ──────────────────────────────────────────── */
function refresh() {
  api('/api/telemetry').then(function (d) {
    var pwm = (d.pwm_l || 0) + '/' + (d.pwm_r || 0);
    st.innerHTML = '<i class="dot"></i>' + (d.status || '?') + ' · ' + pwm;
    if (d.vol !== undefined && document.activeElement !== vol) { vol.value = d.vol; volv.textContent = d.vol; }
    info.textContent = '状态 ' + (d.status || '?') + '   占空比 ' + pwm +
      '\n信号 ' + (d.rssi || 0) + ' dBm   内存占用 ' + (d.mem || 0) + '%' +
      '\n运行 ' + (d.uptime || 0) + ' 秒   音量 ' + (d.vol === undefined ? '--' : d.vol) +
      '\n\n按住方向键走，松手即停。没速度的话先看这里的状态。';
  }).catch(offline);
}
refresh();
setInterval(refresh, 1000);
</script></body></html>)HTMLPAGE";

#endif  // __REMOTE_PAGE_H__
