"""Check the additional scientific claims. Uses Python 3.11+; --full also needs python-flint 0.9.0."""
import argparse,hashlib,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def main(full):
    if not __debug__:
        raise SystemExit('Use Python without -O; the proof checkers use assertions.')
    manifest=json.loads((ROOT/'files.json').read_text())
    for name,digest in manifest['input_sha256'].items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
            raise SystemExit('Different scientific input: '+name)
    commands=[('witness',['optimize.py','--check','result.json']),
              ('witness',['budget_curve.py','--check','curve.json'])]
    if full:
        commands += [('fields',['verify_extensions.py','--check','extensions.json']),
                     ('comparison',['verify_models.py','--check','models.json']),
                     ('gaussian',['certificate.py','--verify','certificate.json']),
                     ('gaussian',['audit_readback.py','certificate.json']),
                     ('comparison',['compare_target.py','../gaussian/certificate.json','--check','same-target.json'])]
    for sub,args in commands:
        subprocess.run([sys.executable,'-B',*args],cwd=ROOT/sub,check=True)
    print('PASS:',len(commands),'scientific checkers and',len(manifest['input_sha256']),'source/input bindings.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--full',action='store_true');a=p.parse_args();main(a.full)
