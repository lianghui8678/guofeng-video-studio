"""Validate structure before opening in Jianying; never invent a UI verification result."""
from pathlib import Path
import argparse,json
def main():
    p=argparse.ArgumentParser();p.add_argument('draft',type=Path);p.add_argument('--report',type=Path);a=p.parse_args();draft=a.draft.resolve(strict=True)
    data=json.loads((draft/'draft_content.json').read_text(encoding='utf-8-sig'))
    ids={m['id'] for rows in data['materials'].values() if isinstance(rows,list) for m in rows if isinstance(m,dict) and 'id' in m}
    tracks=data['tracks'];audios=[t for t in tracks if t['type']=='audio']
    assert len(audios)==1 and audios[0]['name']=='中文旁白' and len(data['materials']['audios'])==1
    for track in tracks:
        for s in track['segments']:
            assert s['material_id'] in ids and all(x in ids for x in s.get('extra_material_refs',[]))
            timer=s['target_timerange'];assert 0<=timer['start']<timer['start']+timer['duration']<=data['duration']
    for kind in ('audios','videos'):
        for m in data['materials'][kind]:
            f=Path(m['path']).resolve(strict=True);assert f.is_relative_to((draft/'Resources').resolve())
    for m in data['materials']['texts']:
        text=json.loads(m['content'])['text'];assert len(text)<=10 and '\n' not in text
    images=next(t for t in tracks if t['name']=='镜头底片')
    assert all(s['common_keyframes'] for s in images['segments'])
    assert len(data['materials']['transitions'])==len(images['segments'])-1
    assert not any('music' in f.name.lower() or 'effect' in f.name.lower() for f in (draft/'Resources').iterdir())
    record=dict(passed=True,duration_us=data['duration'],tracks=[dict(type=t['type'],name=t['name'],segments=len(t['segments'])) for t in tracks],all_media_self_contained=True,original_narration_only=True,all_text_lines_at_most_ten_characters=True,native_image_motion=True,editable_transitions=len(data['materials']['transitions']),ui_open_verified=False,native_font_rendering_ui_verified=False)
    (a.report or draft.parent.parent/'jianying-check.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(record,ensure_ascii=False))
if __name__=='__main__':main()
