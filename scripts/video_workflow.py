"""Portable local workflow. Image generation and visual review belong to the host Agent."""
from pathlib import Path
import argparse,difflib,hashlib,io,json,math,os,re,shutil,subprocess,sys,wave

HERE=Path(__file__).resolve().parent
SKILL=HERE.parent
sys.path.insert(0,str(HERE/'core'))

def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,value):Path(p).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
def norm(s):return re.sub(r'[^\w]','',s).lower()
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def command(args,**kwargs):return subprocess.run([str(x) for x in args],check=True,**kwargs)
def probe(p):return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(p)]))
def adts(p):return subprocess.check_output(['ffmpeg','-v','error','-i',str(p),'-map','0:a:0','-c:a','copy','-f','adts','pipe:1'])
def within(root,path):
    root=Path(root).resolve();path=Path(path).resolve()
    if not path.is_relative_to(root):raise ValueError('Project path escapes output directory: '+str(path))
    return path
def pipeline(run):
    import pipeline as engine
    engine.load_style(run)
    return engine

def resolve_font(value=None):
    if value:
        p=Path(value).expanduser().resolve(strict=True)
        return p
    choices=[Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts/msyhbd.ttc',Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'),Path('/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc')]
    for p in choices:
        if p.is_file():return p.resolve()
    raise ValueError('Chinese caption font missing. Supply --font and --font-family. Windows Microsoft YaHei or an installed Noto CJK font is supported.')

def init(a):
    run=a.run.resolve()
    if (run/'script.txt').exists():raise FileExistsError('Use a new run folder')
    source=a.script.resolve(strict=True)
    original=source.read_text(encoding='utf-8-sig')
    if not norm(original):raise ValueError('Empty narration script')
    run.mkdir(parents=True,exist_ok=True)
    for name in ('assets','qa','source','covers/source','fonts'):(run/name).mkdir(exist_ok=True,parents=True)
    shutil.copy2(source,run/'source/original-script.txt')
    (run/'script.txt').write_text(original,encoding='utf-8')
    style=read(SKILL/'templates/style.json')
    font=resolve_font(a.font)
    style.update(caption_font_file=str(font),caption_font=a.font_family or ('Microsoft YaHei' if font.name.lower().startswith('msyh') else 'Noto Sans CJK SC'))
    for name in ('MaShanZheng-Regular.ttf','OFL.txt'):shutil.copy2(SKILL/'assets/fonts'/name,run/'fonts'/name)
    style['keyword_font_file']=str(run/'fonts/MaShanZheng-Regular.ttf')
    write(run/'style.json',style)
    write(run/'project.json',dict(version='2.0.0',title=a.title or original.splitlines()[0].strip('，。！？'),audio_policy='original-only',max_caption_characters=10,original_script_sha256=sha(run/'source/original-script.txt'),run=str(run)))
    write(run/'plan.json',dict(title=a.title or '本期视频',scenes=[],titles=[],annotations=[]))
    captions(argparse.Namespace(run=run))
    return dict(run=str(run),font=str(font),next='ingest audio; review caption candidates; generate semantic storyboard and images')

def ingest(a):
    run=a.run.resolve();source=a.audio.resolve(strict=True)
    if (run/'narration.wav').exists():raise FileExistsError('Audio already ingested; create a new revision')
    original=run/'source'/('original-audio'+source.suffix.lower())
    if original.exists() and sha(original)!=sha(source):raise FileExistsError('A different original audio is already archived; create a new revision')
    if not original.exists():shutil.copy2(source,original)
    assert sha(original)==sha(source)
    stream=next(s for s in probe(original)['streams'] if s['codec_type']=='audio')
    is_aac=stream['codec_name']=='aac'
    if not is_aac and not a.allow_aac_encode:
        raise ValueError('Original file archived. This source is not AAC. Pass --allow-aac-encode for one documented delivery-format conversion, or supply AAC when encoded-bitstream identity is required.')
    mux=['-c:a','copy'] if is_aac else ['-c:a','aac','-b:a','192k']
    command(['ffmpeg','-nostdin','-v','error','-y','-i',original,'-map','0:a:0','-vn',*mux,run/'original-audio.m4a'])
    # The editable draft keeps the source PCM at its original sample rate/channels.
    bits=int(stream.get('bits_per_raw_sample') or stream.get('bits_per_sample') or 16)
    pcm_codec='pcm_s32le' if bits>16 else 'pcm_s16le'
    command(['ffmpeg','-nostdin','-v','error','-y','-i',original,'-map','0:a:0','-vn','-c:a',pcm_codec,run/'narration.wav'])
    with wave.open(str(run/'narration.wav')) as f:
        duration=f.getnframes()/f.getframerate()
        record=dict(source_codec=stream['codec_name'],original_file=original.relative_to(run).as_posix(),original_sha256=sha(original),delivery_aac_copied_from_input=is_aac,delivery_audio_format_conversion=not is_aac,draft_pcm_codec=pcm_codec,duration_seconds=duration,sample_rate=f.getframerate(),channels=f.getnchannels())
    write(run/'voice-source.json',record)
    if duration>read(run/'style.json')['max_duration_seconds']:raise ValueError('Audio exceeds 15 minutes. Preserve original; create an approved shorter version, never silently cut or accelerate.')
    if is_aac:assert adts(original)==adts(run/'original-audio.m4a')
    return record

def transcribe(a):
    run=a.run.resolve()
    if (run/'asr-raw.json').exists():raise FileExistsError('Preserve raw ASR; write a different run or review it')
    local_cfg_path=SKILL/'.local.json'
    local_cfg=read(local_cfg_path) if local_cfg_path.is_file() else {}
    site_paths=(
        [p for p in os.environ.get('VIDEO_STUDIO_ASR_SITE','').split(os.pathsep) if p]
        or [p for p in os.environ.get('FOREST_ASR_SITE','').split(os.pathsep) if p]
        or [p for p in local_cfg.get('asr_site',[]) if p]
    )
    for p in site_paths:
        if os.path.isdir(p) and p not in sys.path:sys.path.insert(0,p)
    handles=[];original_path=os.environ.get('PATH','')
    if os.name=='nt':
        dll_dirs=(
            [p for p in os.environ.get('VIDEO_STUDIO_ASR_DLL_DIRS','').split(os.pathsep) if p]
            or [p for p in os.environ.get('FOREST_ASR_DLL_DIRS','').split(os.pathsep) if p]
            or [p for p in local_cfg.get('asr_dll_dirs',[]) if p]
        )
        dll_dirs=[p for p in dll_dirs if os.path.isdir(p)]
        if dll_dirs:os.environ['PATH']=os.pathsep.join(dll_dirs+[original_path])
        for p in dll_dirs:
            handles.append(os.add_dll_directory(p))
    try:
        from faster_whisper import WhisperModel
        import numpy as np
        model=WhisperModel(str(a.model.resolve(strict=True)),device=a.device,compute_type='float16' if a.device=='cuda' else 'int8',cpu_threads=8,local_files_only=True)
        pcm=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-i',str(run/'narration.wav'),'-vn','-ac','1','-ar','16000','-f','s16le','pipe:1'])
        samples=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768
        segments,_=model.transcribe(samples,language='zh',beam_size=5,word_timestamps=True,initial_prompt=a.prompt or '请使用简体中文记录普通话。')
        words=[dict(text=w.word,start=w.start,end=w.end) for s in segments for w in s.words or []]
    finally:
        for h in handles:h.close()
        os.environ['PATH']=original_path
    if not words:raise ValueError('No measured words returned')
    write(run/'asr-raw.json',words)
    return dict(words=len(words),next='review; resolve each difference before align')

def simplified(s):
    if os.name=='nt':
        import ctypes
        target=ctypes.create_unicode_buffer(len(s)*2+1)
        n=ctypes.windll.kernel32.LCMapStringEx('',0x02000000,s,len(s),target,len(target),None,None,0)
        if n:s=target[:n]
    return s

def review(a):
    run=a.run.resolve();expected=norm((run/'script.txt').read_text(encoding='utf-8-sig'))
    raw=read(run/'asr-raw.json');heard='';owners=[]
    for row in raw:
        value=norm(simplified(row['text']));heard+=value;owners.extend([row]*len(value))
    if not owners:raise ValueError('ASR has no timed words')
    accepted=read(a.corrections) if a.corrections else []
    matcher=difflib.SequenceMatcher(None,expected,heard,autojunk=False)
    issues=[];words=[]
    for kind,b,e,c,d in matcher.get_opcodes():
        source,recognized=expected[b:e],heard[c:d]
        if kind!='equal':
            item=dict(index=len(issues)+1,kind=kind,source=source,recognized=recognized,start=owners[min(c,len(owners)-1)]['start'],end=owners[min(max(c,d-1),len(owners)-1)]['end'],context=expected[max(0,b-12):e+12],reviewed=False)
            matches=[r for r in accepted if all(r.get(k)==item[k] for k in ('index','kind','source','recognized'))]
            if matches:
                fix=matches[0]
                if fix.get('decision') not in ('transcription','particle-variant') or not fix.get('note'):raise ValueError('Each accepted correction needs a decision and evidence note')
                item.update(reviewed=True,decision=fix['decision'],note=fix['note'])
            issues.append(item)
            if not item['reviewed']:continue
        if kind=='insert':continue
        if kind=='delete':raise ValueError('Missing spoken text has no measured interval. Re-transcribe this span or repair the authorized voice; do not invent timestamps.')
        if e-b==d-c:words.extend(dict(text=ch,start=row['start'],end=row['end']) for ch,row in zip(source,owners[c:d]))
        else:words.append(dict(text=source,start=owners[c]['start'],end=owners[d-1]['end']))
    report=dict(raw_match=matcher.ratio(),issues=issues,all_reviewed=all(x['reviewed'] for x in issues))
    write(run/'recognition-review.json',report)
    if report['all_reviewed']:
        assert ''.join(w['text'] for w in words)==expected
        write(run/'asr-words.json',words)
    return report

def captions(a):
    run=a.run.resolve();source=(run/'script.txt').read_text(encoding='utf-8-sig')
    path=run/'caption-source.txt'
    if path.exists():
        parts=[p.strip() for p in path.read_text(encoding='utf-8-sig').splitlines() if p.strip()]
        assert norm(''.join(parts))==norm(source),'Caption breaks changed original script'
        long=[p for p in parts if len(p)>10]
        if long:raise ValueError('Break these by meaning, not arbitrary character slicing: '+repr(long))
        return dict(approved_breaks=True,captions=len(parts),maximum=max(map(len,parts)))
    clauses=[re.sub(r'[^\w]','',s) for s in re.split(r'[，,。；;！？!?、：:\r\n]+',source)]
    parts=[p for p in clauses if p]
    path.write_text('\n'.join(parts)+'\n',encoding='utf-8')
    long=[p for p in parts if len(p)>10]
    write(run/'caption-break-review.json',dict(needs_semantic_breaks=long,maximum_allowed=10))
    return dict(candidates_created=True,needs_semantic_breaks=long,next='Agent edits caption-source.txt by meaning; run captions again to validate')

def align(a):
    captions(a);run=a.run.resolve();engine=pipeline(run)
    seconds=math.ceil(engine.duration(run/'narration.wav')*engine.FPS)/engine.FPS
    rows=engine.align(run,seconds)
    return dict(captions=len(rows),seconds=seconds)

def plan(a):
    run=a.run.resolve();engine=pipeline(run);cues=read(run/'cues.json')
    board=read(a.storyboard);expected=norm((run/'script.txt').read_text(encoding='utf-8-sig'))
    owners=[w for w in engine.read_words(run) for _ in norm(w['text'])]
    def locate(row):
        if 'start' in row:return round(row['start']*24)/24
        key=norm(row['anchor']);positions=[];pos=expected.find(key)
        while pos>=0:positions.append(pos);pos=expected.find(key,pos+1)
        if 'after_char' in row:positions=[p for p in positions if p>=row['after_char']]
        if len(positions)!=1:raise ValueError('Anchor must be unique or set start/after_char: '+row['anchor'])
        return round(owners[positions[0]]['start']*24)/24
    base=[]
    for row in board['scenes']:
        r=dict(row,start=locate(row));r.pop('anchor',None);r.pop('after_char',None);base.append(r)
    base.sort(key=lambda s:s['start']);base[0]['start']=0
    seconds=math.ceil(engine.duration(run/'narration.wav')*24)/24
    keywords=board.get('bone_keywords',['骨'])
    bone_cues=[c for c in cues if any(k in c['text'] for k in keywords)]
    library=board.get('bone_library',[]);regions=[]
    if bone_cues and not library and board.get('require_bone_visuals',True):raise ValueError('Bone mentions need a bone_library or a manually covered plan')
    for i,c in enumerate(bone_cues if library else []):
        start=max(0,math.floor(c['start']*24)/24)
        end=min(seconds,math.ceil(max(c['end']+.3,start+3.4)*24)/24)
        if regions and start-regions[-1]['end']<2.2:regions[-1]['end']=max(regions[-1]['end'],end)
        else:regions.append(dict(start=start,end=end,asset=library[i%len(library)]))
    times=sorted({0.0,seconds,*[s['start'] for s in base],*[r[k] for r in regions for k in ('start','end')]})
    scenes=[]
    for start,end in zip(times,times[1:]):
        region=next((r for r in regions if r['start']<=start<r['end']),None)
        row=dict(region['asset']) if region else dict(next(s for s in reversed(base) if s['start']<=start))
        if scenes and scenes[-1]['file']==row['file']:continue
        bone=bool(region or row.get('bone'));z0,z1=(1.014,1.095) if bone else (1.012,1.065)
        if len(scenes)%3==1:z0,z1=z1,z0
        row.update(start=start,bone=bone,zoom_start=row.get('zoom_start',z0),zoom_end=row.get('zoom_end',z1))
        scenes.append(row)
    for i in range(len(scenes)-1,0,-1):
        end=scenes[i+1]['start'] if i+1<len(scenes) else seconds
        if not scenes[i].get('bone') and end-scenes[i]['start']<1.8:del scenes[i]
    titles=[]
    for row in board.get('titles',[]):
        t=dict(row);t['start']=locate(t);t['end']=t.get('end',t['start']+t.get('duration',2.6));t.pop('anchor',None);t.pop('after_char',None);titles.append(t)
    annotations=list(board.get('annotations',[]))
    for i,s in enumerate(scenes):
        if s.get('bone'):annotations.append(dict(text='骨骼示意',start=s['start'],end=scenes[i+1]['start'] if i+1<len(scenes) else seconds,size=42,center=[880,320],color='#FFF1D1'))
    result=dict(title=board.get('title',read(run/'project.json')['title']),scenes=scenes,titles=titles,annotations=annotations)
    write(run/'plan.json',result);write(run/'bone-cue-coverage.json',dict(bone_cues=bone_cues,regions=regions))
    return dict(shots=len(scenes),bone_cues=len(bone_cues),note='Review semantics and brief resumes, then generate/import all scene assets')

def import_image(a):
    from PIL import Image
    run=a.run.resolve();source=a.source.resolve(strict=True)
    if not re.fullmatch(r'[A-Za-z0-9_-]+',a.id):raise ValueError('Image ID must be a safe filename stem')
    suffix=source.suffix.lower()
    if suffix not in ('.png','.jpg','.jpeg','.webp'):raise ValueError('Use a raster image file')
    target=within(run,run/'assets'/(a.id+suffix))
    if target.exists():raise FileExistsError('Keep prior asset; choose a versioned ID')
    with Image.open(source) as im:size=list(im.size);im.verify()
    shutil.copy2(source,target);assert sha(source)==sha(target)
    meta=read(run/'asset-sources.json') if (run/'asset-sources.json').exists() else []
    meta.append(dict(id=a.id,file=target.relative_to(run).as_posix(),source=str(source),sha256=sha(target),dimensions=size,generator=a.generator))
    write(run/'asset-sources.json',meta)
    return meta[-1]

def contact_sheet(a):
    from PIL import Image,ImageOps,ImageDraw
    run=a.run.resolve();files=sorted({s['file'] for s in read(run/'plan.json')['scenes']})
    sheet=Image.new('RGB',(1200,math.ceil(len(files)/8)*286),'#17211b');draw=ImageDraw.Draw(sheet)
    for i,f in enumerate(files):
        with Image.open(within(run,run/f)) as im:thumb=ImageOps.fit(im.convert('RGB'),(144,256),Image.Resampling.LANCZOS)
        x,y=i%8*150,i//8*286;sheet.paste(thumb,(x+3,y+3));draw.text((x+4,y+262),Path(f).stem,fill='white')
    sheet.save(run/'qa/asset-sheet.jpg',quality=95)
    return dict(contact_sheet=str(run/'qa/asset-sheet.jpg'),requires_visual_review=True)

def preflight(run):
    captions(argparse.Namespace(run=run))
    style=read(run/'style.json');p=read(run/'plan.json')
    assert style['music_generator']=='none' and style['music_gain']==0
    if any((run/f).exists() for f in ('music.wav','effects.wav','effects-plan.json','ambient.wav')):raise ValueError('This skill version is pure original narration; use a separate authorized revision for additional audio')
    if not p['scenes']:raise ValueError('Missing semantic storyboard')
    for group in ('titles','annotations'):
        for row in p.get(group,[]):
            if '\n' in row['text'] or len(row['text'])>10:raise ValueError('Every on-screen line must be single-line <=10 chars')
    for s in p['scenes']:
        f=within(run,run/s['file'])
        if not f.is_file():raise FileNotFoundError(f)
        if s.get('shot_size') not in '远全中近特':raise ValueError('Set shot_size to 远/全/中/近/特')
    names=[Path(s['file']).name for s in p['scenes']]
    if len(set(names))!=len({s['file'] for s in p['scenes']}):raise ValueError('Different sources share one basename; native draft resources would collide')

def render(a):
    run=a.run.resolve();preflight(run);engine=pipeline(run)
    def voice_only(folder,seconds):
        with wave.open(str(folder/'narration.wav')) as f:params=f.getparams();pcm=f.readframes(f.getnframes())
        count=max(0,round(seconds*params.framerate)-params.nframes)
        with wave.open(str(folder/'voice.wav'),'wb') as f:f.setparams(params);f.writeframes(pcm+bytes(count*params.nchannels*params.sampwidth))
        engine.run(['ffmpeg','-nostdin','-v','error','-y','-i',folder/'picture.mp4','-i',folder/'original-audio.m4a','-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','copy','-t',seconds,'-movflags','+faststart',folder/'final.mp4'],folder,'mux-original.log')
        write(folder/'audio-policy.json',dict(background_music=False,sound_effects=False,encoded_delivery_aac_preserved=True,source_format_conversion=read(folder/'voice-source.json')['delivery_audio_format_conversion'],tail_silence_samples=count))
    engine.finish_audio=voice_only
    engine.render(run,allow_overwrite=a.overwrite)
    return dict(video=str(run/'final.mp4'))

def verify(a):
    from PIL import Image,ImageFont
    run=a.run.resolve();preflight(run)
    result=read(run/'render-result.json');style=read(run/'style.json');p=read(run/'resolved-plan.json');cues=read(run/'cues.json')
    info=probe(run/'final.mp4');v=next(s for s in info['streams'] if s['codec_type']=='video')
    assert (v['width'],v['height'],v['r_frame_rate'])==(1080,1920,'24/1')
    assert int(v['nb_frames'])==result['frames'] and result['duration_seconds']<=900
    command(['ffmpeg','-v','error','-xerror','-i',run/'final.mp4','-f','null','-'])
    assert adts(run/'final.mp4')==adts(run/'original-audio.m4a')
    voice=read(run/'voice-source.json');archive=within(run,run/voice['original_file'])
    assert sha(archive)==voice['original_sha256']
    if voice['delivery_aac_copied_from_input']:assert adts(archive)==adts(run/'final.mp4')
    assert norm(''.join(c['text'] for c in cues))==norm((run/'script.txt').read_text(encoding='utf-8-sig'))
    for c in cues:
        assert len(c['text'])<=10 and '\n' not in c['text'] and 0<=c['start']<c['end']<=result['duration_seconds']
        assert ImageFont.truetype(style['caption_font_file'],c['size_px']).getlength(c['text'])<=style['caption_max_width']
    with wave.open(str(run/'narration.wav')) as f:params=f.getparams();original=f.readframes(f.getnframes())
    with wave.open(str(run/'voice.wav')) as f:assert f.getparams()[:3]==params[:3] and f.readframes(params.nframes)==original
    # AAC import is lossless at the encoded level; other source codecs are documented separately.
    if voice['delivery_aac_copied_from_input']:
        decoded=subprocess.check_output(['ffmpeg','-v','error','-i',str(run/'final.mp4'),'-vn','-c:a',voice['draft_pcm_codec'],'-f',voice['draft_pcm_codec'].replace('pcm_',''),'pipe:1'])
        assert decoded.startswith(original),'Decoded narration changed'
    coverage=read(run/'bone-cue-coverage.json') if (run/'bone-cue-coverage.json').exists() else {'bone_cues':[]}
    for c in coverage['bone_cues']:
        amount=sum(max(0,min(s['end'],c['end'])-max(s['start'],c['start'])) for s in p['scenes'] if s.get('bone'))
        assert amount>=c['end']-c['start']-.06,'Bone word lacks bone image: '+c['text']
    for source in read(run/'asset-sources.json'):assert sha(within(run,run/source['file']))==source['sha256']
    for i,s in enumerate(p['scenes']):
        length=s['end']-s['start']+(style['transition_seconds'] if i else 0)
        signature=hashlib.sha256(json.dumps([s,length,(run/s['file']).stat().st_mtime_ns,style['picture_zoom'],1080,1920,24,3],sort_keys=True).encode()).hexdigest()
        assert read(run/f'shots/{i:03}.json')['signature']==signature,'A source changed after its shot was rendered'
    times=[min(1.3,result['duration_seconds']/4),result['duration_seconds']-1/24,*[(t['start']+t['end'])/2 for t in p.get('titles',[])]]
    times.extend((s['start']+s['end'])/2 for s in p['scenes'][::max(1,len(p['scenes'])//8)])
    sheet=Image.new('RGB',(1080,math.ceil(len(times)/6)*320),'#17211b')
    for i,t in enumerate(times):
        raw=subprocess.check_output(['ffmpeg','-v','error','-ss',str(max(0,t)),'-i',str(run/'final.mp4'),'-frames:v','1','-vf','scale=180:320','-c:v','mjpeg','-f','image2pipe','pipe:1'])
        with Image.open(io.BytesIO(raw)) as im:sheet.paste(im,((i%6)*180,(i//6)*320))
    sheet.save(run/'qa/key-scenes.jpg',quality=95)
    report=dict(passed=True,duration=result['duration_seconds'],frames=result['frames'],captions=len(cues),maximum_caption_characters=max(len(c['text']) for c in cues),full_script_coverage=True,delivery_aac_preserved=True,source_aac_preserved=voice['delivery_aac_copied_from_input'],draft_pcm_preserved=True,full_decode=True,bone_cues_covered=len(coverage['bone_cues']),background_music=False,sound_effects=False,shot_sizes={k:sum(s['shot_size']==k for s in p['scenes']) for k in '远全中近特'},visual_review='pending_agent',listening_review='not_performed')
    write(run/'verification.json',report);return report

def covers(a):
    from PIL import Image
    import zipfile
    run=a.run.resolve();folder=run/'covers';briefs=read(a.briefs);records=[]
    (folder/'source').mkdir(parents=True,exist_ok=True)
    if len(briefs)!=3:raise ValueError('Provide exactly three independent covers')
    preview=Image.new('RGB',(1440,640),'#122218');source_hashes=set()
    for i,b in enumerate(briefs):
        source=Path(b['source'])
        if not source.is_absolute():source=run/source
        source=source.resolve(strict=True);title=b['title'];subtitle=b.get('subtitle','');label=b['label']
        digest=sha(source)
        if digest in source_hashes:raise ValueError('Three independent covers require three different source images')
        source_hashes.add(digest)
        if any('\n' in t or len(t)>10 for t in title+[subtitle,label]):raise ValueError('Cover text exceeds 10 characters per line')
        stem=b['id']
        if not re.fullmatch(r'[A-Za-z0-9_-]+',stem):raise ValueError('Use a safe cover ID')
        archived=folder/'source'/(stem+source.suffix.lower())
        if not archived.exists():shutil.copy2(source,archived)
        assert sha(archived)==sha(source)
        with Image.open(archived) as im:
            assert abs(im.width/im.height-.75)<.015,'Regenerate 3:4 composition; do not crop away text'
            size=list(im.size);im=im.convert('RGB').resize((1080,1440),Image.Resampling.LANCZOS)
        jpg=folder/(stem+'.jpg');png=folder/(stem+'.png')
        im.save(jpg,quality=96,subsampling=0);im.save(png)
        preview.paste(im.resize((480,640),Image.Resampling.LANCZOS),(480*i,0))
        records.append(dict(b,source=str(archived),source_dimensions=size,jpg=jpg.name,png=png.name,source_sha256=sha(archived)))
    preview.save(folder/'preview.jpg',quality=95)
    write(folder/'cover-sources.json',records)
    with zipfile.ZipFile(folder/'covers.zip','w',zipfile.ZIP_DEFLATED) as z:
        for r in records:
            for k in ('jpg','png'):z.write(folder/r[k],r[k])
    with zipfile.ZipFile(folder/'covers.zip') as z:assert len(z.namelist())==6 and z.testzip() is None
    return dict(covers=3,files=6,zip=str(folder/'covers.zip'),visual_review='pending_agent')

def doctor(a):
    result=dict(python=sys.version.split()[0],ffmpeg=shutil.which('ffmpeg'),ffprobe=shutil.which('ffprobe'),image_generation='provided by host Agent, not bundled',voicebox='optional local app; profile not bundled')
    for name in ('Pillow','numpy','pyJianYingDraft','faster-whisper'):
        try:
            from importlib.metadata import version
            result[name]=version(name)
        except Exception:result[name]=None
    try:result['caption_font']=str(resolve_font(a.font))
    except ValueError as e:result['caption_font']=str(e)
    if result['ffmpeg']:
        filters=subprocess.check_output(['ffmpeg','-hide_banner','-filters'],stderr=subprocess.DEVNULL,text=True)
        result['ass_filter']=' ass ' in filters;result['xfade_filter']=' xfade ' in filters
    if a.model:result['model_exists']=a.model.is_dir()
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    def add(name,handler,run=True):
        s=sub.add_parser(name);s.set_defaults(handler=handler)
        if run:s.add_argument('run',type=Path)
        return s
    s=add('init',init);s.add_argument('--script',type=Path,required=True);s.add_argument('--title');s.add_argument('--font',type=Path);s.add_argument('--font-family')
    s=add('ingest',ingest);s.add_argument('--audio',type=Path,required=True);s.add_argument('--allow-aac-encode',action='store_true')
    s=add('transcribe',transcribe);s.add_argument('--model',type=Path,required=True);s.add_argument('--device',choices=['cpu','cuda'],default='cpu');s.add_argument('--prompt')
    s=add('review',review);s.add_argument('--corrections',type=Path)
    add('captions',captions);add('align',align)
    s=add('plan',plan);s.add_argument('--storyboard',type=Path,required=True)
    s=add('import-image',import_image);s.add_argument('--source',type=Path,required=True);s.add_argument('--id',required=True);s.add_argument('--generator',default='host image generation')
    add('contact-sheet',contact_sheet)
    s=add('render',render);s.add_argument('--overwrite',action='store_true')
    add('verify',verify)
    s=add('covers',covers);s.add_argument('--briefs',type=Path,required=True)
    s=add('doctor',doctor,False);s.add_argument('--font',type=Path);s.add_argument('--model',type=Path)
    a=p.parse_args();result=a.handler(a)
    if result is not None:print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
