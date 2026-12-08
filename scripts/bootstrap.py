"""Install Python dependencies into a chosen project-owned venv; never install system apps."""
from pathlib import Path
import argparse,json,os,subprocess,sys,venv
os.environ.setdefault('PYTHONUTF8','1')
HERE=Path(__file__).resolve().parent
def main():
    p=argparse.ArgumentParser();p.add_argument('--venv',type=Path,required=True);p.add_argument('--with-asr',action='store_true');p.add_argument('--check-only',action='store_true');p.add_argument('--model-repo');p.add_argument('--model-dir',type=Path);a=p.parse_args()
    destination=a.venv.expanduser().resolve()
    executable=destination/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not a.check_only:
        if not executable.exists():venv.EnvBuilder(with_pip=True).create(destination)
        for name in ['requirements.txt']+(['requirements-asr.txt'] if a.with_asr else []):
            subprocess.run([str(executable),'-m','pip','install','-r',str(HERE.parent/name)],check=True)
    if not executable.exists():raise FileNotFoundError('No configured runtime at '+str(destination))
    if a.model_repo:
        if not a.model_dir:raise ValueError('--model-repo requires --model-dir')
        # Download only the explicitly selected model, never on normal render calls.
        subprocess.run([str(executable),'-c','from huggingface_hub import snapshot_download; import sys; snapshot_download(repo_id=sys.argv[1],local_dir=sys.argv[2])',a.model_repo,str(a.model_dir.resolve())],check=True)
    subprocess.run([str(executable),str(HERE/'video_workflow.py'),'doctor'],check=True)
    print(json.dumps(dict(runtime=str(executable),system_apps_installed=False,model_downloaded=bool(a.model_repo)),ensure_ascii=False))
if __name__=='__main__':main()
