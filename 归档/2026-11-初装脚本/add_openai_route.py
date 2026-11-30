# 给 robot 模块加 OpenAI 兼容接口（阶段 2 用：社区服务端把它当大模型）
import os, shutil

p = os.path.join(os.path.expanduser('~'), '.dsh', 'plugins-data', 'aurabot', 'modules', 'robot', 'index.mjs')
bk = r'D:\Aurabot\work\backup\2026-11-10'
os.makedirs(bk, exist_ok=True)
shutil.copy2(p, os.path.join(bk, 'robot-index-before-openai.mjs'))

s = open(p, encoding='utf-8').read()

block = """    // ---------- OpenAI 兼容接口（阶段 2：给 xiaozhi 社区服务端当"大模型"用） ----------
    function msgText(m) {
      if (!m) return ''
      const c = m.content
      if (typeof c === 'string') return c
      if (Array.isArray(c)) {
        return c.map((x) => {
          if (typeof x === 'string') return x
          if (x && typeof x.text === 'string') return x.text
          return ''
        }).join('\\n')
      }
      return ''
    }

    api.route('/v1/models', async () => ({
      object: 'list',
      data: [
        { id: 'dafeiyu', object: 'model', created: 0, owned_by: 'aurabot' },
        { id: 'robot', object: 'model', created: 0, owned_by: 'aurabot' },
      ],
    }))

    api.route('/v1/chat/completions', async (req, res) => {
      let body = {}
      try { body = await api.core.http.body(req) } catch { return { error: { message: '读不到请求体', type: 'invalid_request_error' } } }
      const msgs = Array.isArray(body.messages) ? body.messages : []
      const users = msgs.filter((m) => m && m.role === 'user')
      const lastUser = users.length ? users[users.length - 1] : msgs[msgs.length - 1]
      let prompt = msgText(lastUser).trim()
      if (!prompt) return { error: { message: '没有 user 消息', type: 'invalid_request_error' } }

      const pre = api.settings().shortStyle !== false ? String(api.settings().stylePrefix || '') : ''
      const t0 = Date.now()
      let reply = ''
      try {
        reply = String((await api.think(pre ? pre + '\\n' + prompt : prompt)) || '').trim()
      } catch (err) {
        log.warn('robot/openai: think 失败 ' + ((err && err.message) || err))
        return { error: { message: 'think 失败: ' + ((err && err.message) || err), type: 'server_error' } }
      }
      log.info(`robot/openai: ${prompt.slice(0, 20)} → ${reply.slice(0, 20)} (${Date.now() - t0}ms)`)

      const id = 'chatcmpl-' + Date.now().toString(36)
      const created = Math.floor(Date.now() / 1000)

      // 流式：对面要 stream 就真发 SSE 分片（服务端一般要流式）
      if (body.stream && res && typeof res.write === 'function') {
        const chunk = (delta, finish) => JSON.stringify({
          id, object: 'chat.completion.chunk', created, model: body.model || 'dafeiyu',
          choices: [{ index: 0, delta, finish_reason: finish || null }],
        })
        res.writeHead(200, { 'content-type': 'text/event-stream; charset=utf-8', 'cache-control': 'no-cache', connection: 'keep-alive' })
        res.write('data: ' + chunk({ role: 'assistant', content: reply }) + '\\n\\n')
        res.write('data: ' + chunk({}, 'stop') + '\\n\\n')
        res.write('data: [DONE]\\n\\n')
        res.end()
        return
      }

      return {
        id, object: 'chat.completion', created, model: body.model || 'dafeiyu',
        choices: [{ index: 0, message: { role: 'assistant', content: reply }, finish_reason: 'stop' }],
        usage: { prompt_tokens: 0, completion_tokens: 0, total_tokens: 0 },
      }
    })

"""

anchor = "    // POST /listen {audio(base64 或 dataURL), token?, sample?} —— 录音进，文字 + 她的语音出"
if anchor in s and "/v1/chat/completions" not in s:
    s = s.replace(anchor, block + anchor, 1)
    open(p, 'w', encoding='utf-8', newline='').write(s)
    print('已加入 /v1/chat/completions 与 /v1/models')
elif "/v1/chat/completions" in s:
    print('已经加过了')
else:
    print('!! 找不到锚点，未修改')
