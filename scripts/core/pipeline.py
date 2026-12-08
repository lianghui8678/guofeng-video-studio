"""Reusable reference-style renderer. Inputs are semantic plan + actual word times."""
from pathlib import Path
import argparse,difflib,hashlib,json,math,re,shutil,subprocess,wave
import numpy as np
from PIL import Image,ImageDraw,ImageFont

ROOT=Path(__file__).resolve().parent
STYLE=json.loads((ROOT/'style.json').read_text(encoding='utf-8'))
W,H,FPS=STYLE['width'],STYLE['height'],STYLE['fps']

def load_style(folder):
    """A run snapshot takes precedence so previous deliveries remain reproducible."""
    global W,H,FPS
    profile=Path(folder)/'style.json'
    if not profile.exists():profile=ROOT/'style.json'
    STYLE.clear();STYLE.update(json.loads(profile.read_text(encoding='utf-8')))
    for key in ['caption_font_file','keyword_font_file']:
        value=STYLE.get(key)
        if value and not Path(value).is_file():
            for candidate in [Path(folder)/'fonts'/Path(value).name,ROOT/'fonts'/Path(value).name]:
                if candidate.is_file():STYLE[key]=str(candidate);break
    W,H,FPS=STYLE['width'],STYLE['height'],STYLE['fps']
    return profile

def run(cmd,folder,log):
    with (folder/log).open('w',encoding='utf-8') as output:
        subprocess.run([str(x) for x in cmd],cwd=folder,stdout=output,stderr=subprocess.STDOUT,check=True)

def final_video_encoder(folder):
    encoder = STYLE.get('video_encoder', 'libx264')
    if encoder == 'auto':
        probe = subprocess.run([
            'ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', f'color=s={W}x{H}:r={FPS}',
            '-frames:v', '1', '-c:v', 'h264_nvenc', '-preset', 'p5', '-tune', 'hq', '-f', 'null', '-',
        ], capture_output=True, text=True, encoding='utf-8', errors='replace')
        encoder = 'h264_nvenc' if probe.returncode == 0 else 'libx264'
        if probe.returncode:
            (folder/'nvenc-probe.log').write_text(probe.stderr, encoding='utf-8')
            print('NVENC probe failed. Using libx264. See nvenc-probe.log.', flush=True)
    if encoder == 'h264_nvenc':
        return encoder, ['-preset', 'p5', '-tune', 'hq', '-rc', 'vbr', '-cq', '18', '-b:v', '0']
    if encoder == 'libx264':
        return encoder, ['-crf', '18', '-preset', 'fast', '-threads', '3']
    raise ValueError(f'Unknown video_encoder: {encoder}')

def write(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
def duration(file):return float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(file)]))
def narration_file(folder):return folder/STYLE.get('narration_file','narration.mp3')
def normalize(text):return re.sub(r'[^\w]','',text).lower()

def read_words(folder):
    data=json.loads((folder/'asr-words.json').read_text(encoding='utf-8'))
    if isinstance(data,dict):
        if 'transcript' in data:data=data['transcript']
        if isinstance(data,dict) and 'words' in data:data=data['words']
        elif isinstance(data,dict) and 'segments' in data:data=[word for segment in data['segments'] for word in segment.get('words',[])]
    if not isinstance(data,list):raise ValueError('No ASR word list found')
    words=[]
    for row in data:
        text=row.get('text',row.get('word',''))
        start=row.get('start',row.get('start_time'));end=row.get('end',row.get('end_time'))
        if start is None and 'begin_ms' in row:start=row['begin_ms']/1000
        if end is None and 'end_ms' in row:end=row['end_ms']/1000
        if start is None or end is None:raise ValueError('Missing measured word timestamps')
        words.append(dict(text=text,start=float(start),end=float(end)))
    return words

def align(folder,seconds):
    source=(folder/'script.txt').read_text(encoding='utf-8-sig').strip()
    words=read_words(folder);recognized='';owner=[]
    for i,word in enumerate(words):
        value=normalize(word['text']);recognized+=value;owner.extend([i]*len(value))
    expected=normalize(source);matcher=difflib.SequenceMatcher(None,expected,recognized,autojunk=False)
    mapping={};issues=[]
    approved=json.loads((folder/'approved-corrections.json').read_text(encoding='utf-8')) if (folder/'approved-corrections.json').exists() else []
    for tag,a,b,c,d in matcher.get_opcodes():
        if tag=='equal':mapping.update({a+i:c+i for i in range(b-a)})
        elif tag=='replace' and b-a==d-c and {'source':expected[a:b],'recognized':recognized[c:d]} in approved:
            mapping.update({a+i:c+i for i in range(b-a)})
        else:issues.append(dict(kind=tag,source=expected[a:b],recognized=recognized[c:d],source_range=[a,b],recognized_range=[c,d]))
    write(folder/'alignment-review.json',dict(match_ratio=matcher.ratio(),unresolved=issues,approved=approved,method='ASR actual word intervals; no evenly distributed character timing'))
    if issues:raise ValueError('Unresolved speech/script mismatch. Review alignment-review.json, correct ASR or narration, then resume.')
    caption_source=folder/'caption-source.txt'
    caption_text=caption_source.read_text(encoding='utf-8-sig') if caption_source.exists() else source
    if normalize(caption_text)!=expected:raise ValueError('Caption phrasing must preserve the spoken text')
    parts=[]
    clauses=caption_text.splitlines() if caption_source.exists() else re.split(r'[，。！？；、\n]+',source)
    for clause in clauses:
        clause=clause.strip()
        if not clause:continue
        while len(clause)>STYLE['caption_max_chars']:
            parts.append(clause[:STYLE['caption_max_chars']]);clause=clause[STYLE['caption_max_chars']:]
        if clause:parts.append(clause)
    cues=[];position=0
    for text in parts:
        length=len(normalize(text));first=words[owner[mapping[position]]];last=words[owner[mapping[position+length-1]]]
        cues.append(dict(text=text,start=first['start'],end=last['end']));position+=length
    assert position==len(expected)
    for i,cue in enumerate(cues):
        next_start=cues[i+1]['start'] if i+1<len(cues) else seconds
        cue['end']=min(seconds,next_start,cue['end']+.10)
        if not 0<=cue['start']<cue['end']<=seconds+.01:raise ValueError('Invalid subtitle interval')
    write(folder/'cues.json',cues)
    return cues

def ass_time(t):
    cs=round(t*100);return f'{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}'
def srt_time(t):
    ms=round(t*1000);return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
def escape_ass(text):return text.replace('\\','').replace('{','').replace('}','').replace('\n','\\N')
def ass_color(value):
    if not re.fullmatch(r'#[0-9a-fA-F]{6}',value):raise ValueError('Color must be #RRGGBB')
    return '&H00'+value[5:7]+value[3:5]+value[1:3]

def fitted_size(text,preferred,font_file=None,max_width=None):
    size=preferred
    while size>=42:
        font=ImageFont.truetype(font_file or STYLE['caption_font_file'],size)
        if max(font.getlength(line) for line in text.split('\n'))<=(max_width or STYLE['caption_max_width']):return size
        size-=1
    raise ValueError('Text cannot fit safely')

def subtitles(folder,cues,plan):
    header=f'''[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
ScaledBorderAndShadow: yes
WrapStyle: 2
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Caption,{STYLE['caption_font']},{STYLE['caption_size_px']},{ass_color(STYLE['caption_color'])},&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,{STYLE['caption_outline_px']},{STYLE['caption_shadow_px']},5,40,40,0,1
Style: Keyword,{STYLE['keyword_font']},{STYLE['keyword_size_px']},{ass_color(STYLE['keyword_color'])},&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,{STYLE['keyword_outline_px']},{STYLE['keyword_shadow_px']},5,40,40,0,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
'''
    lines=[];auxiliary=[];visible=[]
    titles=plan.get('titles',[])
    for cue in cues:
        size=fitted_size(cue['text'],STYLE['caption_size_px']);cue['size_px']=size
        x,y=STYLE['caption_center'];tag=f'{{\\pos({x},{y})\\fs{size}}}'
        intervals=[(cue['start'],cue['end'])]
        for title in titles:
            if not title.get('replaces_caption',False):continue
            updated=[]
            for start,end in intervals:
                if title['end']<=start or title['start']>=end:updated.append((start,end));continue
                if start<title['start']:updated.append((start,title['start']))
                if title['end']<end:updated.append((title['end'],end))
            intervals=updated
        for start,end in intervals:
            if end-start<1/FPS:continue
            visible.append(dict(cue,start=start,end=end))
            if STYLE.get('caption_backdrop'):
                font=ImageFont.truetype(STYLE['caption_font_file'],size)
                half_width=math.ceil(font.getlength(cue['text']) / 2 + size * .28)
                half_height=math.ceil(size * .57)
                rect=f'm 0 0 l {2*half_width} 0 {2*half_width} {2*half_height} 0 {2*half_height}'
                box=f'{{\\an7\\pos({x-half_width},{y-half_height})\\p1\\bord0\\shad0\\1c&H0D1014&\\1a&H65&}}'
                lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Caption,,0,0,0,,{box}{rect}")
            lines.append(f"Dialogue: 2,{ass_time(start)},{ass_time(end)},Caption,,0,0,0,,{tag}{escape_ass(cue['text'])}")
    for title in titles:
        font_file=STYLE.get('keyword_font_file',STYLE['caption_font_file'])
        size=fitted_size(title['text'],title.get('size',STYLE['keyword_size_px']),font_file)
        x,y=title.get('center',STYLE['keyword_center'])
        if title.get('entrance',STYLE.get('keyword_entrance','pop'))=='quiet':
            fade_in,fade_out=STYLE.get('keyword_fade_ms',[70,110]);scale=STYLE.get('keyword_scale_from',98)
            motion=f'\\fscx{scale}\\fscy{scale}\\t(0,160,\\fscx100\\fscy100)\\fad({fade_in},{fade_out})'
        else:
            t1,t2=STYLE['keyword_pop_ms'];motion=f'\\fscx75\\fscy75\\frz-4\\t(0,{t1},\\fscx112\\fscy112\\frz0)\\t({t1},{t2},\\fscx100\\fscy100)\\fad(40,90)'
        tag=f'{{\\pos({x},{y})\\fs{size}{motion}}}'
        lines.append(f"Dialogue: 1,{ass_time(title['start'])},{ass_time(title['end'])},Keyword,,0,0,0,,{tag}{escape_ass(title['text'])}")
        title['size_px']=size
        for key,sign in [('pinyin',-1),('citation',1)]:
            if not title.get(key):continue
            small=fitted_size(title[key],title.get(key+'_size',STYLE.get(key+'_size_px',42)))
            gap=STYLE.get(key+'_gap_px',24)
            ty=round(y+sign*(size*len(title['text'].split('\n'))/2+gap+small/2))
            row=dict(text=title[key],start=title['start'],end=title['end'],size_px=small,center=[x,ty],kind=key)
            auxiliary.append(row)
            smalltag=f'{{\\pos({x},{ty})\\fs{small}\\bord3\\shad3\\fad(70,110)}}'
            lines.append(f"Dialogue: 3,{ass_time(title['start'])},{ass_time(title['end'])},Caption,,0,0,0,,{smalltag}{escape_ass(title[key])}")
    for note in plan.get('annotations',[]):
        if not 0<=note['start']<note['end']:raise ValueError('Invalid annotation interval')
        size=fitted_size(note['text'],note.get('size',42));x,y=note.get('center',[540,1810])
        row=dict(text=note['text'],start=note['start'],end=note['end'],size_px=size,center=[x,y],kind=note.get('kind','annotation'))
        color = note.get('color')
        color_tag = f'\\1c&H{ass_color(color)[4:]}&' if color else ''
        if color:
            row['color'] = color
        auxiliary.append(row)
        tag=f'{{\\pos({x},{y})\\fs{size}{color_tag}\\bord2\\shad2\\fad(80,80)}}'
        lines.append(f"Dialogue: 3,{ass_time(note['start'])},{ass_time(note['end'])},Caption,,0,0,0,,{tag}{escape_ass(note['text'])}")
    (folder/'subtitles.ass').write_text(header+'\n'.join(lines)+'\n',encoding='utf-8-sig')
    (folder/'subtitles.srt').write_text('\n\n'.join(f"{i+1}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['text']}" for i,c in enumerate(cues)),encoding='utf-8-sig')
    write(folder/'cues.json',cues);write(folder/'resolved-titles.json',titles)
    write(folder/'visible-captions.json',visible);write(folder/'auxiliary-text.json',auxiliary)

def resolve_plan(folder,cues,seconds):
    plan=json.loads((folder/'plan.json').read_text(encoding='utf-8'))
    for scene in plan['scenes']:
        if 'anchor' in scene:
            hits=[c for c in cues if normalize(scene['anchor']) in normalize(c['text'])]
            if len(hits)>1:raise ValueError('Ambiguous scene anchor; use start seconds: '+scene['anchor'])
            hit=hits[0] if hits else None
            if hit is None:raise ValueError(f"Scene anchor not found: {scene['anchor']}")
            scene['start']=round(hit['start']*FPS)/FPS
    scenes=plan['scenes'];scenes[0]['start']=0.0
    for i,scene in enumerate(scenes):
        scene['end']=scenes[i+1]['start'] if i+1<len(scenes) else seconds
        if scene['end']<=scene['start']:raise ValueError('Scene intervals must be ordered and positive')
        if not (folder/scene['file']).is_file():raise ValueError('Missing scene media: '+scene['file'])
    for title in plan.get('titles',[]):
        if 'anchor' in title:
            hits=[c for c in cues if normalize(title['anchor']) in normalize(c['text'])]
            if len(hits)>1:raise ValueError('Ambiguous title anchor; use start/end seconds: '+title['anchor'])
            hit=hits[0] if hits else None
            if hit is None:raise ValueError('Title anchor not found: '+title['anchor'])
            title['start']=hit['start'];title['end']=min(seconds,title['start']+title.get('duration',1.6))
    write(folder/'resolved-plan.json',plan);return plan

def finish_audio(folder,seconds):
    raise RuntimeError('Use video_workflow.py render; it installs the original-audio muxer.')

def render(folder,allow_overwrite=False):
    folder=Path(folder).resolve();folder.mkdir(exist_ok=True)
    profile=load_style(folder)
    if profile!=folder/'style.json':
        write(folder/'style.json',STYLE);profile=folder/'style.json'
    if (folder/'final.mp4').exists() and not allow_overwrite:raise ValueError('Preserve existing final; use a new revision or explicit --overwrite')
    audio_duration=duration(narration_file(folder));frames=math.ceil(audio_duration*FPS);seconds=frames/FPS
    max_seconds=STYLE['max_duration_seconds']
    if seconds>max_seconds:raise ValueError(f'Actual narration exceeds {max_seconds} seconds. Shorten a copy of the script; keep the ending and a natural pace.')
    cues=align(folder,seconds);plan=resolve_plan(folder,cues,seconds);subtitles(folder,cues,plan)
    if STYLE.get('require_video_scenes') and any(s.get('kind','image')!='video' for s in plan['scenes']):
        raise ValueError('This production requires moving video in every scene; still-image camera motion is not accepted.')
    shots=folder/'shots';shots.mkdir(exist_ok=True);transition=STYLE['transition_seconds'];clips=[]
    early_blend=STYLE.get('transition_alignment')=='end_at_anchor'
    for i,scene in enumerate(plan['scenes']):
        overlap=(transition if i>0 else 0) if early_blend else (transition if i+1<len(plan['scenes']) else 0)
        d=scene['end']-scene['start']+overlap
        count=math.ceil(d*FPS-1e-9) if transition else round(d*FPS)
        output=shots/f'{i:03}.mp4';clips.append(output)
        signature=hashlib.sha256(json.dumps([scene,d,(folder/scene['file']).stat().st_mtime_ns,STYLE['picture_zoom'],W,H,FPS,3],sort_keys=True).encode()).hexdigest()
        cache=output.with_suffix('.json')
        if output.exists() and cache.exists() and json.loads(cache.read_text())['signature']==signature:continue
        if scene.get('kind','image')=='image':
            z0=scene.get('zoom_start',STYLE['picture_zoom'][0]);z1=scene.get('zoom_end',STYLE['picture_zoom'][1])
            focus_x=scene.get('focus_x',.5);focus_y=scene.get('focus_y',.5)
            img=Image.open(folder/scene['file']).convert('RGB')
            iw,ih=img.size;target_ar=W/H
            if iw/ih>target_ar:
                base_h=float(ih);base_w=base_h*target_ar
            else:
                base_w=float(iw);base_h=base_w/target_ar
            base_x0=(iw-base_w)/2.0;base_y0=(ih-base_h)/2.0
            cmd=['ffmpeg','-nostdin','-v','warning','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',str(FPS),'-i','pipe:0','-an','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-threads','3',str(output)]
            with (folder/f'render-shot-{i}.log').open('w',encoding='utf-8') as logf:
                proc=subprocess.Popen(cmd,cwd=folder,stdin=subprocess.PIPE,stdout=logf,stderr=subprocess.STDOUT)
                try:
                    denom=max(count-1,1)
                    for frame_idx in range(count):
                        t=frame_idx/denom;smooth=t*t*(3.0-2.0*t)
                        z=z0+(z1-z0)*smooth
                        cw=base_w/z;ch=base_h/z
                        x0=base_x0+(base_w-cw)*focus_x;y0=base_y0+(base_h-ch)*focus_y
                        frame=img.resize((W,H),Image.Resampling.BICUBIC,box=(x0,y0,x0+cw,y0+ch))
                        proc.stdin.write(frame.tobytes())
                finally:
                    if proc.stdin:proc.stdin.close()
                rc=proc.wait()
                if rc!=0:raise subprocess.CalledProcessError(rc,cmd)
        else:
            if duration(folder/scene['file'])-scene.get('source_start',0)<d-.04:raise ValueError('Video source is too short; choose a longer source or explicitly change the scene')
            filt=f'scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1,format=yuv420p'
            command=['ffmpeg','-v','warning','-y','-ss',scene.get('source_start',0),'-i',folder/scene['file'],'-vf',filt,'-t',d]
            run(command+['-an','-c:v','libx264','-preset','fast','-crf','19','-threads','3',output],folder,f'render-shot-{i}.log')
        write(cache,dict(signature=signature));print('Rendered scene',i+1,len(plan['scenes']),flush=True)
    command=['ffmpeg','-v','warning','-y']
    if transition:
        for clip in clips:command+=['-i',clip]
        filters=[];previous='0:v'
        for i in range(1,len(clips)):
            offset=plan['scenes'][i]['start']-(transition if early_blend else 0)
            if offset<0:raise ValueError('Transition overlaps start of timeline; shorten it')
            tag=f'x{i}';filters.append(f'[{previous}][{i}:v]xfade=transition=fade:duration={transition}:offset={offset}[{tag}]');previous=tag
        if filters:
            command+=['-filter_complex_threads','2','-filter_complex',';'.join(filters),'-map',f'[{previous}]']
        command+=['-an','-t',seconds,'-c:v','libx264','-pix_fmt','yuv420p','-crf','19','-preset','fast','-threads','3',folder/'plate.mp4']
    else:
        listing=folder/'shots.ffconcat'
        listing.write_text('ffconcat version 1.0\n'+''.join(f"file 'shots/{clip.name}'\n" for clip in clips),encoding='ascii')
        command+=['-f','concat','-safe','1','-i',listing,'-an','-c:v','copy',folder/'plate.mp4']
    run(command,folder,'assemble.log')
    # DirectWrite may not enumerate recently installed fonts in this process.
    # Load the chosen files explicitly, without bundling fonts in delivery ZIPs.
    fonts=folder/'.render-fonts';fonts.mkdir(exist_ok=True)
    for font_file in {STYLE['caption_font_file'],STYLE.get('keyword_font_file',STYLE['caption_font_file'])}:
        source=Path(font_file)
        if not source.is_file():raise ValueError('Required font missing: '+font_file)
        shutil.copy2(source,fonts/source.name)
    encoder, encoder_options = final_video_encoder(folder)
    run(['ffmpeg','-v','info','-y','-i',folder/'plate.mp4','-vf','ass=subtitles.ass:fontsdir=.render-fonts','-an','-c:v',encoder,'-pix_fmt','yuv420p',*encoder_options,folder/'picture.mp4'],folder,'text-render.log')
    expected_font=STYLE.get('keyword_font_expected_postscript')
    if plan.get('titles') and expected_font:
        log=(folder/'text-render.log').read_text(encoding='utf-8',errors='replace')
        if not any('fontselect:' in line and ' -> '+expected_font+',' in line for line in log.splitlines()):
            raise ValueError('Title font was substituted. Resolve the font family name before delivery.')
    finish_audio(folder,seconds)
    motion_mode=STYLE.get('motion_mode','generated stills with controlled push; video sources supported')
    write(folder/'render-result.json',dict(width=W,height=H,fps=FPS,frames=frames,duration_seconds=seconds,source_voice_seconds=audio_duration,max_duration_seconds=max_seconds,scene_count=len(clips),caption_count=len(cues),titles=plan.get('titles',[]),listening_review='not_performed',motion_mode=motion_mode,engine='FFmpeg + ASS + Pillow',style_profile=str(profile),video_encoder=encoder))
    print('COMPLETE',folder/'final.mp4',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('--overwrite',action='store_true');a=p.parse_args();render(a.run,a.overwrite)
