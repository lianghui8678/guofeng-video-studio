"""Use the selected authorized LOCAL Voicebox profile without bundling a voice."""
from pathlib import Path
import argparse,json,os,subprocess,sys
os.environ.setdefault('PYTHONUTF8','1')
HERE=Path(__file__).resolve().parent
def main():
    p=argparse.ArgumentParser();p.add_argument('script',type=Path);p.add_argument('output',type=Path);p.add_argument('--config',type=Path);p.add_argument('--url',default='http://127.0.0.1:17493');p.add_argument('--plan-only',action='store_true');p.add_argument('--timeout',type=int,default=1800);a=p.parse_args()
    env=dict(os.environ,FOREST_VOICEBOX_URL=a.url)
    if a.config:env['FOREST_VOICEBOX_CONFIG']=str(a.config.resolve(strict=True))
    if not a.plan_only:
        if not a.config:raise ValueError('Select your own authorized profile via --config; the package contains no voice clone')
        config=json.loads(a.config.read_text(encoding='utf-8-sig'))
        if not config.get('profile_id'):raise ValueError('Voicebox profile_id is empty')
    command=[sys.executable,str(HERE/'core/voicebox_cli.py'),str(a.script.resolve()),str(a.output.resolve()),'--timeout',str(a.timeout)]
    if a.plan_only:command.append('--plan-only')
    subprocess.run(command,env=env,check=True)
if __name__=='__main__':main()
