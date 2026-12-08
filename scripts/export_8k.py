"""Explicitly labelled 8K-size upscale, preserving final AAC. Not native 8K."""
from pathlib import Path
import argparse,json,subprocess,hashlib
def execute(cmd,log):
    with log.open('w',encoding='utf-8') as f:subprocess.run([str(x) for x in cmd],stdout=f,stderr=subprocess.STDOUT,check=True)
def main():
    p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('--overwrite',action='store_true');p.add_argument('--cpu',action='store_true',help='Explicitly allow a potentially very slow CPU 8K export');a=p.parse_args();run=a.run.resolve()
    output=run/'final-8k-upscaled.mp4'
    if output.exists() and not a.overwrite:raise FileExistsError('Keep existing export; use a new revision or --overwrite')
    source=run/'final.mp4'
    encode=(['-vf','scale=4320:7680:flags=lanczos','-c:v','libx265','-preset','medium','-crf','20'] if a.cpu else ['-vf','scale_cuda=w=4320:h=7680:interp_algo=lanczos','-c:v','hevc_nvenc','-preset','p5','-tune','hq','-rc','vbr','-cq','20','-b:v','0'])
    hardware=[] if a.cpu else ['-hwaccel','cuda','-hwaccel_output_format','cuda']
    cmd=['ffmpeg','-nostdin','-v','warning','-y',*hardware,'-i',str(source),'-map','0:v:0',*encode,'-tag:v','hvc1']
    test=run/'qa/8k-hardware-test.mp4'
    execute(cmd+['-frames:v','2','-an',str(test)],run/'qa/8k-hardware-test.log')
    execute(cmd+['-map','0:a:0','-c:a','copy','-movflags','+faststart',str(output)],run/'qa/8k-encode.log')
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(output)]))
    video=next(s for s in probe['streams'] if s['codec_type']=='video')
    expected=json.loads((run/'render-result.json').read_text(encoding='utf-8'))
    assert (video['width'],video['height'],video['codec_name'],int(video['nb_frames']))==(4320,7680,'hevc',expected['frames'])
    subprocess.run(['ffmpeg','-v','error','-xerror',*hardware,'-i',str(output),'-f','null','-'],check=True)
    def adts(f):return subprocess.check_output(['ffmpeg','-v','error','-i',str(f),'-vn','-c:a','copy','-f','adts','pipe:1'])
    assert adts(output)==adts(source)
    digest=hashlib.sha256()
    with output.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):digest.update(chunk)
    record=dict(passed=True,file=output.name,width=4320,height=7680,frames=int(video['nb_frames']),full_decode=True,original_aac_preserved=True,native_8k_source=False,method='1080P -> Lanczos 4x size upscale -> HEVC; no new source detail claimed',bytes=output.stat().st_size,sha256=digest.hexdigest())
    (run/'8k-verification.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(record,ensure_ascii=False))
if __name__=='__main__':main()
