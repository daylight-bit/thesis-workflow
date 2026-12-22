from PIL import Image, ImageDraw
from pathlib import Path
base = Path(r"F:\论文监控\thesis-workflow-new-2026-3-9\thesis-workflow-new-2026-1-29\output\chaozhou_final_safe_revision\render_check_最终候选\pages_png")
files = ["page-0001.png","page-0002.png","page-0004.png","page-0005.png","page-0006.png","page-0007.png","page-0009.png","page-0010.png","page-0022.png","page-0023.png","page-0028.png","page-0062.png","page-0063.png"]
thumbs=[]
for f in files:
    img=Image.open(base/f).convert('RGB')
    img.thumbnail((360, 510), Image.LANCZOS)
    canvas=Image.new('RGB',(380,560),'white')
    d=ImageDraw.Draw(canvas)
    d.text((10,8),f,fill=(0,0,0))
    canvas.paste(img,((380-img.width)//2,40))
    thumbs.append(canvas)
cols=3
rows=(len(thumbs)+cols-1)//cols
sheet=Image.new('RGB',(cols*380,rows*560),(235,235,235))
for i,t in enumerate(thumbs):
    sheet.paste(t,((i%cols)*380,(i//cols)*560))
out=base.parent/'关键页视觉核验_contact_sheet.png'
sheet.save(out)
print(out)
