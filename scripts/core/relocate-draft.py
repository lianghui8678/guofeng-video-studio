"""Move an unopened source draft: run this file inside the extracted draft folder."""
from pathlib import Path
import json,shutil
folder=Path(__file__).resolve().parent
content=folder/'draft_content.json'
try:data=json.loads(content.read_text(encoding='utf-8'))
except (UnicodeError,json.JSONDecodeError):raise SystemExit('Use the original ZIP. A draft already saved by Jianying may be encrypted.')
for kind in ['videos','audios']:
    for m in data['materials'].get(kind,[]):
        p=folder/'Resources'/Path(m['path'].replace('\\','/')).name
        if not p.is_file():raise SystemExit('Missing media: '+str(p))
        m['path']=str(p)
shutil.copy2(content,folder/'draft_content.before-relocate.json')
content.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
meta=folder/'draft_meta_info.json'
obj=json.loads(meta.read_text(encoding='utf-8'))
obj.update({'draft_cover':str(folder/'draft_cover.jpg'),'draft_fold_path':str(folder),'draft_root_path':str(folder.parent)})
meta.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf-8')
print('Media paths repaired:',folder)
