from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

doc = Document()

# 全局中文字体
style = doc.styles['Normal']
style.font.name = '微软雅黑'
style.font.size = Pt(10.5)
style.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

def h(text, level=1):
    p = doc.add_heading(text, level=level)
    for r in p.runs:
        r.font.name = '微软雅黑'
        r._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
        r.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
    return p

def para(text, bold=False):
    p = doc.add_paragraph()
    r = p.add_run(text)
    r.bold = bold
    r.font.name = '微软雅黑'
    r._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
    return p

def bullets(items):
    for it in items:
        p = doc.add_paragraph(it, style='List Bullet')
        for r in p.runs:
            r.font.name = '微软雅黑'
            r._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

def steps(items):
    for it in items:
        p = doc.add_paragraph(it, style='List Number')
        for r in p.runs:
            r.font.name = '微软雅黑'
            r._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

title = doc.add_heading('大肥鱼机器人项目 · 当前进度与下一步', level=0)
for r in title.runs:
    r.font.name = '微软雅黑'
    r._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
    r.font.size = Pt(20)

p = doc.add_paragraph()
r = p.add_run('更新于 2026-11-05 晚　|　当前阶段：阶段 1（等快递）')
r.font.size = Pt(9)
r.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
r.font.name = '微软雅黑'
r._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

# 一
h('一、一句话现状', 1)
para('她已经会听、会想、会说，而且用的是自己的人格、记忆和声音；现在只差一副身体——套件已下单，等快递。', True)

# 二
h('二、已经做完并且验证过的', 1)
bullets([
    '机器人在 DSH 里的接口（modules/robot）：/chat 说话、/listen 听录音、/filler 垫场句、/persona 切人格',
    '局域网中继 relay（0.0.0.0:8765）：解决"DSH 只监听本机、手机和板子连不进来"',
    '手机 / 电脑网页自测页：打字或按住说话，她的文字和声音都能回来',
    '语音识别走小米 mimo-v2.5-asr（没新开账号、没多花钱）',
    '语音合成用阿yan 音色，和 QQ 上完全一致',
    '延迟从 38 秒优化到 3.5 秒（垫场句 + 只念第一句）',
    '人格和记忆完全复用：走 api.think，和 QQ 同一条管线，没有另起炉灶',
    '动手前已备份到 D:\\Aurabot\\work\\backup\\2026-11-05\\',
])

# 三
h('三、已经买的东西（¥62.5）', 1)
para('淘宝：ESP32-S3 N16R8 AI小智面包板 DIY 0.91寸屏套件（无需焊接，只需接线组装）')
table = doc.add_table(rows=1, cols=3)
table.style = 'Table Grid'
hdr = table.rows[0].cells
for i, t in enumerate(['件', '型号', '备注']):
    hdr[i].text = t
    for pr in hdr[i].paragraphs:
        for rr in pr.runs:
            rr.bold = True
            rr.font.name = '微软雅黑'
            rr._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

rows = [
    ('开发板', 'ESP32-S3-WROOM-1 N16R8', '必须 N16R8，N8R2 不能用'),
    ('麦克风', 'INMP441', '已焊排针'),
    ('功放', 'MAX98357A', '已焊排针'),
    ('喇叭', '腔体喇叭 3W', '接功放音频+/-'),
    ('面包板', '400 孔 ×2', '电源轨竖向连通'),
    ('线材', '140 跳线盒 + 杜邦线 + USB 线', 'USB 必须是数据线'),
    ('屏幕', '0.91 寸 SSD1306', '这一轮先不接'),
    ('按键', '3 个', '这一轮不用，用板载 BOOT 键'),
]
for a, b, c in rows:
    cells = table.add_row().cells
    for i, v in enumerate([a, b, c]):
        cells[i].text = v
        for pr in cells[i].paragraphs:
            for rr in pr.runs:
                rr.font.name = '微软雅黑'
                rr._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
                rr.font.size = Pt(9)

# 四
h('四、你现在还要做什么（等快递这几天）', 1)
steps([
    '注册小智账号：手机打开 xiaozhi.me，用手机号注册（到货要在里面"添加设备"）',
    '记住随身 WiFi 的 2.4G 名称和密码（板子只认 2.4G，不认 5G；有双频就记 2.4G 那个）',
    '有空就把电脑上那套再玩几次（http://127.0.0.1:8765/），熟悉她的反应速度和说话方式',
    '到货后照《到货后操作指南》一步步做，第一天的目标只有一个：让她跟官方服务说上两句话',
])

# 五
h('五、每次要用机器人时的前提（记住这三条）', 1)
bullets([
    '笔记本开着，DSH 在运行',
    '中继在跑：双击 robot\\relay\\run-relay.cmd（同一个端口别开两个）',
    '板和笔记本连同一个 WiFi（格行随身 WiFi）',
])
para('晚上笔记本关机 = 她"不在"，这是正常状态，不是故障。', True)

# 六
h('六、文件都在哪', 1)
bullets([
    '总路线（为什么这么排、每个坑）：机器人项目路线-v2.md',
    '到货后照着做（6 步 + 排错表）：到货后操作指南.md',
    '代码：robot\\ 目录（模块、中继、网页自测页）',
    '备份：D:\\Aurabot\\work\\backup\\2026-11-05\\',
])

# 七
h('七、几个必须记住的坑', 1)
bullets([
    '开发板绝对不能买 N8R2，会卡在编译上（你已买对）',
    'USB 线必须是数据线，充电线烧不了固件',
    '板子只连 2.4G WiFi',
    '屏和按键这一轮都不接，先保证能听会说',
    '接线上电前先确认没短路（万用表量 GND 与 3V3 不通）',
    'Candies 音色那个样本是坏的（别人在群里听到的也不是 Candies），想修随时说',
])

# 八
h('八、接下来还有哪些阶段', 1)
bullets([
    '阶段 1（进行中）：到货 → 烧官方固件 → 连官方服务验证硬件',
    '阶段 2（关卡）：把设备指向你笔记本上的 192.168.1.199:8765，让她真正"住"进板子',
    '阶段 3：加轮子会动（"过来""停"），再考虑小舵机做点头歪头',
    '回家后（约 60 天后）：才是 7×24 在线，届时再做喊名唤醒、夜间兜底这些',
])

doc.save(r'C:\Users\Ayan\Desktop\大肥鱼\大肥鱼机器人-当前进度与下一步.docx')
print('ok')
