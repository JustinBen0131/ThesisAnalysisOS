"""Rebuild the four additional verification PDFs with the supplied typesetting files."""
from pathlib import Path
import argparse,subprocess,tempfile,shutil
root=Path(__file__).resolve().parent
p=argparse.ArgumentParser(description=__doc__);p.add_argument('output',type=Path);args=p.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory() as temp:
    work=Path(temp)
    for name in ['new-results.tex','threshold.tex','extensions.tex','finite-window.tex','budget-curve.pdf']:
        shutil.copyfile(root/'typesetting'/name,work/name)
    shutil.copyfile(root/'fields'/'extension-proof.tex',work/'extension-proof.tex')
    shutil.copyfile(root/'witness'/'budget-section.tex',work/'budget-section.tex')
    for name in ['new-results','threshold','extensions','finite-window']:
        for _ in range(2):
            subprocess.run(['pdflatex','-no-shell-escape','-interaction=batchmode','-halt-on-error',name+'.tex'],cwd=work,check=True,stdout=subprocess.DEVNULL)
        shutil.copyfile(work/(name+'.pdf'),out/(name+'.pdf'))
