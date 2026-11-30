import sys
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

p = r"C:\Users\Ayan\Documents\xwechat_files\wxid_gkm06v58e99k22_591a\msg\file\2026-11\小型桌面_室内机器人项目最终版路线文档.docx"
doc = Document(p)
out = []
body = doc.element.body
for child in body.iterchildren():
    tag = child.tag.split('}')[-1]
    if tag == 'p':
        t = Paragraph(child, doc).text
        out.append(t)
    elif tag == 'tbl':
        tbl = Table(child, doc)
        for row in tbl.rows:
            out.append(" | ".join(c.text.replace("\n", " ") for c in row.cells))
        out.append("")
txt = "\n".join(out)
open(r"C:\Users\Ayan\Desktop\大肥鱼\doc_text.txt", "w", encoding="utf-8").write(txt)
print(len(txt))
