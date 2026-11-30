"""Read an optional reviewed Pages fingerprint from the GitHub merge commit."""
import argparse
from pathlib import Path
import re
import subprocess


def release_source(repo, commit):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()

    head = git("rev-parse", "--verify", commit + "^{commit}")
    trailer = git("show", "-s", "--format=%(trailers:key=Reviewed-Site-SHA256)", head)
    if not trailer:
        return head, None
    digest = trailer.partition(":")[2].strip()
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("The merge must name one complete reviewed site fingerprint.")
    parents = git("show", "-s", "--format=%P", head).split()
    if len(parents) != 2:
        raise ValueError("A fingerprinted release must be a two-parent pull request merge.")
    reviewed = parents[1]
    if git("rev-parse", reviewed + "^{tree}") != git("rev-parse", head + "^{tree}"):
        raise ValueError("The merge changed the reviewed source tree. Review the new source before deploying.")
    return reviewed, digest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit")
    args = parser.parse_args()
    source, digest = release_source(Path.cwd(), args.commit)
    print(source, digest or "-")
