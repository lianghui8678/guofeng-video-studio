"""Create a self-contained native subtitle/title/voice/music draft, without installing it."""
from pathlib import Path
import argparse,json,shutil,subprocess,zipfile
import pyJianYingDraft as draft

def add_still_shots(script, folder, resources, scenes, style, rng, to_us, fps):
    materials={}
    for index,scene in enumerate(scenes):
        source=folder/scene['file']
        if source not in materials:
            copy=resources/source.name
            shutil.copy2(source,copy)
            materials[source]=draft.VideoMaterial(str(copy))
        duration=rng(scene['start'],scene['end'])
        zoom0=scene.get('zoom_start',style['picture_zoom'][0])
        zoom1=scene.get('zoom_end',style['picture_zoom'][1])
        fx,fy=scene.get('focus_x',.5),scene.get('focus_y',.5)
        segment=draft.VideoSegment(materials[source],duration,volume=0,clip_settings=draft.ClipSettings(
            scale_x=zoom0,scale_y=zoom0,transform_x=2*(zoom0-1)*(.5-fx),transform_y=2*(zoom0-1)*(fy-.5)))
        last_frame=max(0,duration.duration-round(1000000/fps))
        for at in (.0,.25,.5,.75,1.0):
            offset=round(last_frame*at)
            amount=at*at*(3-2*at)
            zoom=zoom0+(zoom1-zoom0)*amount
            segment.add_keyframe(draft.KeyframeProperty.uniform_scale,offset,zoom)
            if fx!=.5:segment.add_keyframe(draft.KeyframeProperty.position_x,offset,2*(zoom-1)*(.5-fx))
            if fy!=.5:segment.add_keyframe(draft.KeyframeProperty.position_y,offset,2*(zoom-1)*(fy-.5))
        if index+1<len(scenes) and style.get('transition_seconds'):
            segment.add_transition(draft.TransitionType.叠化,duration=to_us(style['transition_seconds']))
        script.add_segment(segment,'镜头底片')

def main():
    p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('--draft-name');p.add_argument('--no-archive',action='store_true');a=p.parse_args();folder=a.run.resolve()
    info=json.loads((folder/'render-result.json').read_text(encoding='utf-8'))
    plan=json.loads((folder/'resolved-plan.json').read_text(encoding='utf-8'))
    cues=json.loads((folder/'cues.json').read_text(encoding='utf-8'))
    if (folder/'visible-captions.json').exists():cues=json.loads((folder/'visible-captions.json').read_text(encoding='utf-8'))
    titles=json.loads((folder/'resolved-titles.json').read_text(encoding='utf-8'))
    style=json.loads((folder/'style.json').read_text(encoding='utf-8')) if (folder/'style.json').exists() else {}
    auxiliary=json.loads((folder/'auxiliary-text.json').read_text(encoding='utf-8')) if (folder/'auxiliary-text.json').exists() else []
    name=a.draft_name or '参考片同款_'+folder.name
    if Path(name).name!=name or any(c in name for c in '<>:"/\\|?*'):raise ValueError('Draft name must be a plain folder name')
    staging=folder/'剪映工程';staging.mkdir(exist_ok=True)
    target=staging/name
    if target.exists():raise ValueError('Draft already exists; keep prior revisions')
    width,height,fps=(info[key] for key in ('width','height','fps'))
    subtitle_track='短句字幕' if style.get('caption_backdrop') else '短句白字幕'
    s=draft.DraftFolder(str(staging)).create_draft(name,width,height,fps=fps)
    for kind,label in [(draft.TrackType.video,'镜头底片'),(draft.TrackType.text,subtitle_track),(draft.TrackType.text,'知识大字'),(draft.TrackType.audio,'中文旁白')]:s.append_track(draft.TrackSpec(kind,name=label))
    aux_tracks={};aux_ends={}
    for index,row in sorted(enumerate(auxiliary),key=lambda item:item[1]['start']):
        base={'pinyin':'拼音与出处','citation':'诗词出处'}.get(row.get('kind'),'素材署名与标识')
        candidate=base;number=1
        while aux_ends.get(candidate,-1)>row['start']:
            number+=1;candidate=base+str(number)
        if candidate not in aux_ends:s.append_track(draft.TrackSpec(draft.TrackType.text,name=candidate))
        aux_tracks[index]=candidate;aux_ends[candidate]=row['end']
    resources=target/'Resources';resources.mkdir()
    native_stills=style.get('draft_native_stills',False)
    if native_stills and any(scene.get('kind','image')!='image' for scene in plan['scenes']):
        raise ValueError('Native stills draft requires image scenes')
    shutil.copy2(folder/'voice.wav',resources/'voice.wav')
    if not native_stills:shutil.copy2(folder/'plate.mp4',resources/'plate.mp4')
    music_gain=0
    bundled_font=None
    if style.get('keyword_font')=='Ma Shan Zheng':
        source=Path(style['keyword_font_file']);license_file=source.parent/'OFL.txt'
        if not license_file.is_file():raise ValueError('OFL font license missing')
        bundled_font=resources/source.name;shutil.copy2(source,bundled_font);shutil.copy2(license_file,resources/'MaShanZheng-OFL.txt')
    to_us=lambda sec:round(round(sec*fps)*1000000/fps)
    def rng(start,end):return draft.Timerange(to_us(start),to_us(end)-to_us(start))
    if native_stills:
        add_still_shots(s,folder,resources,plan['scenes'],style,rng,to_us,fps)
    else:
        mat=draft.VideoMaterial(str(resources/'plate.mp4'))
        for scene in plan['scenes']:
            time=rng(scene['start'],scene['end']);s.add_segment(draft.VideoSegment(mat,time,source_timerange=time,volume=0),'镜头底片')
    fonts={}
    def add_text(row,track,center,outline,shadow,font_file,family):
        x,y=center
        default_color=style.get('caption_color','#FFFFFF') if track==subtitle_track else '#FFFFFF'
        color_hex=row.get('color',default_color).lstrip('#')
        color=tuple(int(color_hex[i:i+2],16)/255 for i in (0,2,4))
        background=draft.TextBackground(color='#14100D',alpha=.60,width=.07,height=.08) if track==subtitle_track and style.get('caption_backdrop') else None
        seg=draft.TextSegment(row['text'],rng(row['start'],row['end']),style=draft.TextStyle(size=row['size_px']/6.67,bold=True,align=1,color=color,max_line_width=.89),border=draft.TextBorder(width=min(100,outline*7)),background=background,shadow=draft.TextShadow(distance=shadow,diffuse=10),clip_settings=draft.ClipSettings(transform_x=2*x/width-1,transform_y=1-2*y/height))
        if row.get('native_pop'):
            seg.add_keyframe(draft.KeyframeProperty.uniform_scale,0,.95)
            seg.add_keyframe(draft.KeyframeProperty.uniform_scale,to_us(.18),1.0)
        s.add_segment(seg,track)
        if font_file:
            if bundled_font and Path(font_file).name==bundled_font.name:font_file=str(bundled_font)
            fonts[seg.material_id]=(font_file,family)
    for cue in cues:
        add_text(cue,subtitle_track,style.get('caption_center',[540,1047]),style.get('caption_outline_px',5),style.get('caption_shadow_px',3),style.get('caption_font_file'),style.get('caption_font'))
    for title in titles:
        x,y=title.get('center',[540,550])
        add_text(title,'知识大字',[x,y],style.get('keyword_outline_px',8),style.get('keyword_shadow_px',6),style.get('keyword_font_file',style.get('caption_font_file')),style.get('keyword_font'))
    for index,row in enumerate(auxiliary):
        add_text(row,aux_tracks[index],row['center'],3,3,style.get('caption_font_file'),style.get('caption_font'))
    total=to_us(info['duration_seconds'])
    def add_audio(name,label,gain):
        mat=draft.AudioMaterial(str(resources/name))
        # Audio metadata may round sub-millisecond frame-derived durations.
        length=min(total,mat.duration)
        s.add_segment(draft.AudioSegment(mat,draft.Timerange(0,length),volume=gain),label)
    add_audio('voice.wav','中文旁白',1)
    if (folder/'ambient.wav').exists():add_audio('ambient.wav','荷塘环境声',style.get('ambient_gain',.035))
    effect_path=folder/'resolved-effects.json'
    if effect_path.exists():
        s.append_track(draft.TrackSpec(draft.TrackType.audio,name='画面音效'))
        effect_materials={}
        for effect in json.loads(effect_path.read_text(encoding='utf-8')):
            source=folder/effect['file']
            if source not in effect_materials:
                local=resources/source.name
                shutil.copy2(source,local)
                effect_materials[source]=draft.AudioMaterial(str(local))
            cue=effect_materials[source]
            start=round(effect['start']*1000000)
            duration=min(cue.duration,total-start)
            s.add_segment(draft.AudioSegment(cue,draft.Timerange(start,duration),volume=effect['gain']),'画面音效')
    s.save()
    data_file=target/'draft_content.json';data=json.loads(data_file.read_text(encoding='utf-8'))
    for material in data['materials'].get('texts',[]):
        if material['id'] in fonts:
            font_file,family=fonts[material['id']]
            content=json.loads(material['content'])
            for text_style in content['styles']:text_style['font']={'path':font_file,'id':''}
            material['content']=json.dumps(content,ensure_ascii=False)
            material.update(font_path=font_file,font_name=family)
    ids={m['id'] for values in data['materials'].values() if isinstance(values,list) for m in values if isinstance(m,dict) and 'id' in m}
    for track in data['tracks']:
        for segment in track['segments']:
            if track['type']=='text':segment['extra_material_refs']=[i for i in segment.get('extra_material_refs',[]) if i in ids]
            assert segment['material_id'] in ids
            assert all(i in ids for i in segment.get('extra_material_refs',[]))
    data_file.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    meta_file=target/'draft_meta_info.json';meta=json.loads(meta_file.read_text(encoding='utf-8'))
    meta.update(draft_name=name,tm_duration=total,draft_fold_path=str(target),draft_root_path=str(staging),draft_cover=str(target/'draft_cover.jpg'))
    meta_file.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    subprocess.run(['ffmpeg','-v','error','-y','-ss','1.2','-i',str(folder/'final.mp4'),'-frames:v','1','-vf','scale=540:960',str(target/'draft_cover.jpg')],check=True)
    root=Path(__file__).resolve().parent
    shutil.copy2(root/'relocate-draft.py',target/'修复素材路径.py')
    if bundled_font:
        with (target/'修复素材路径.py').open('a',encoding='utf-8') as fix:
            fix.write('''
# Repair bundled open-font paths after moving the draft.
for material in data['materials'].get('texts', []):
    font_path = material.get('font_path', '')
    candidate = folder / 'Resources' / Path(font_path).name
    if font_path and candidate.is_file(): material['font_path'] = str(candidate)
    payload = json.loads(material.get('content', '{}'))
    for text_style in payload.get('styles', []):
        font = text_style.get('font', {})
        candidate = folder / 'Resources' / Path(font.get('path', '')).name
        if font.get('path') and candidate.is_file(): font['path'] = str(candidate)
    material['content'] = json.dumps(payload, ensure_ascii=False)
content.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
print('Bundled open-font paths repaired.')
''')
    font_note='书法大字的开放字体与OFL许可已打包；微软雅黑字幕仍依赖系统字体。' if bundled_font else '字体引用本机系统文件，不随包分发；异机需安装对应字体或在剪映中替换。'
    (target/'使用说明.txt').write_text('本工程含可编辑图片运镜、短字幕、章标题、旁白与本期示意标识。未添加配乐或音效。成片与草稿的标题动画不保证逐像素相同。'+font_note+'移动目录后先运行修复素材路径.py，再在剪映退出时放入其设置中的草稿位置。本包已做结构检查，未验证剪映界面中的字体呈现。',encoding='utf-8')
    if not a.no_archive:
        archive=folder/'可编辑剪映工程.zip'
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
            for file in target.rglob('*'):
                if file.is_file():z.write(file,Path(name)/file.relative_to(target))
    report=dict(duration_us=data['duration'],tracks=[dict(type=t['type'],name=t.get('name'),segments=len(t['segments'])) for t in data['tracks']],undefined_references=0,all_media_self_contained=True,system_fonts_not_bundled=True,bundled_open_font=bundled_font.name if bundled_font else None,native_font_rendering_ui_verified=False,ui_open_verified=False,title_motion='editable native scale keyframes' if any(t.get('native_pop') for t in titles) else 'native editable static titles; final MP4 retains ASS animation',music='none; only original narration',native_image_motion=native_stills,editable_transitions=len(data['materials'].get('transitions',[])))
    (folder/'jianying-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__':main()
