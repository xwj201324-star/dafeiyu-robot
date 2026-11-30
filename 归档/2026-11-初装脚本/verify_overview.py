from docx import Document
p = r'C:\Users\Ayan\Desktop\大肥鱼\大肥鱼机器人-当前进度与下一步.docx'
d = Document(p)
ps = [x.text for x in d.paragraphs if x.text.strip()]
print('段落', len(ps), '表格', len(d.tables), '表格行', len(d.tables[0].rows) if d.tables else 0)
print('--- 前 8 段 ---')
for t in ps[:8]:
    print(t)
