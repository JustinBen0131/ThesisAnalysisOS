"""Resolve a paper claim or execute its digest-bound checker from this checkout."""
import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import tempfile
from zipfile import ZipFile
from export_sources import archive_bytes

FAMILY = Path(__file__).resolve().parent
ROOT = FAMILY.parents[2]

def digest(path):
    result = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()

def local(base, name):
    relative = PurePosixPath(name)
    if relative.is_absolute() or ".." in relative.parts or "\\" in name:
        raise ValueError("Expected a relative repository file: " + name)
    path = (base / relative).resolve()
    if not path.is_relative_to(base.resolve()):
        raise ValueError("Repository pointer leaves its data directory: " + name)
    return path

def checked(base, name, expected):
    path = local(base, name)
    if digest(path) != expected:
        raise ValueError("SHA-256 differs for " + str(path.relative_to(ROOT)))
    return path

def extract(archive, dest):
    for item in archive.infolist():
        path = local(dest, item.filename)
        if stat.S_ISLNK(item.external_attr >> 16):
            raise ValueError("The scientific package contains a symbolic link")
        if item.is_dir():
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, path.open("wb") as output:
                shutil.copyfileobj(source, output)

def main():
    manifest = json.loads((FAMILY / "publication.json").read_bytes())
    publication = manifest["editionManifest"]
    edition_file = checked(ROOT, publication["path"], publication["sha256"])
    edition = json.loads(edition_file.read_bytes())
    if edition["version"] != manifest["edition"]:
        raise ValueError("The claim manifest and repository entry refer to different editions")
    software = manifest["software"]
    checked(ROOT, software["versionSource"], software["versionSourceSha256"])
    records = {row["id"]: row for row in edition["assets"]}
    def asset(key):
        row = records[key]
        return checked(edition_file.parent, row["href"], row["sha256"])
    crosswalk = json.loads(asset(manifest["claimMap"]).read_bytes())
    claims = {row["id"]: row for row in crosswalk["claims"]}
    additions = manifest.get("additionalTechnicalClaims", {})
    identifiers = set(claims) | set(additions)
    options = argparse.ArgumentParser(description=__doc__)
    group = options.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true", help="list the published claim IDs and available check names")
    group.add_argument("--claim", metavar="ID", choices=sorted(identifiers), help="resolve one claim to its written proof and relevant checks")
    group.add_argument("--check", choices=list(manifest["checks"]), help="execute the selected original scientific checker")
    if "originalExtensionArchiveSha256" in manifest:
        group.add_argument("--export-extensions", metavar="PATH", type=Path, help="rebuild this edition's extension-source ZIP from the checkout")
    args = options.parse_args()
    print(f"{edition['title']}\nEdition {edition['version']} | {manifest['standing']} | ThesisAnalysisOS {manifest['software']['version']}", flush=True)
    if getattr(args, "export_extensions", None):
        expected = manifest.get("readerExtensionArchiveSha256", manifest["originalExtensionArchiveSha256"])
        data = archive_bytes(FAMILY, expected)
        with args.export_extensions.open("xb") as dest:
            dest.write(data)
        print(f"{expected}  {args.export_extensions}")
        return
    if args.list:
        for name, spec in manifest["checks"].items():
            print(f"{name}: {spec['scope']}")
        print("Claim IDs:", ", ".join(sorted(identifiers)))
        return
    if args.claim:
        row = claims.get(args.claim) or additions[args.claim]
        if args.claim in claims:
            proof = row["primary_technical_source"]
            checksum = crosswalk["sources"][proof]
            derivative = edition.get('evidenceDerivative')
            if derivative and checksum == derivative['originalSha256']:
                proof_id = derivative['archive']
                version_receipt = asset(derivative['receipt'])
                versions = json.loads(version_receipt.read_bytes())
                if versions['originalArchiveSha256'] != checksum or versions['readerArchiveSha256'] != records[proof_id]['sha256']:
                    raise ValueError('The archive version receipt does not identify this evidence')
                print('Original and reader archive checksums:', version_receipt.relative_to(ROOT))
            else:
                proof_id = next(key for key, record in records.items() if record["sha256"] == checksum)
        else:
            proof_id = row["proof"]
        print(row["statement"])
        print("Proof or technical source:", asset(proof_id).relative_to(ROOT))
        if args.claim in additions:
            source = additions[args.claim]
            print("Scientific source in checkout:", checked(FAMILY, source["source"], source["sourceSha256"]).relative_to(ROOT))
        for key, role in [("related_paper_page", "paper"), ("related_record_page", "researchRecord")]:
            if row.get(key) is not None:
                print(f"{asset(edition[role]).relative_to(ROOT)} — page {row[key]}")
        checks = manifest["claimChecks"][args.claim]
        if checks:
            for name in checks:
                print(f"Related numerical or documentary check: --check {name}\n{manifest['checks'][name]['scope']}")
        else:
            print("The written argument and its stated hypotheses establish this claim.")
        return
    name = args.check or manifest["defaultCheck"]
    check = manifest["checks"][name]
    print(check["scope"], flush=True)
    if check["kind"] == "script":
        command = [sys.executable, "-B", str(asset(check["program"])), "--check", str(asset(check["data"]))]
        subprocess.run(command, cwd=ROOT, check=True)
    elif check["kind"] == "archive":
        with tempfile.TemporaryDirectory(prefix="wsh-publication-") as tmp:
            temp = Path(tmp)
            with ZipFile(asset(check["archive"])) as z:
                extract(z, temp)
            entry = local(temp, check["entry"])
            subprocess.run([sys.executable, "-B", str(entry)], cwd=entry.parent, check=True)
    elif check["kind"] == "source":
        for path, checksum in check["files"].items():
            checked(FAMILY, path, checksum)
        entry = local(FAMILY, check["entry"])
        subprocess.run([sys.executable, "-B", str(entry), *check["arguments"]], cwd=entry.parent, check=True)
    else:
        raise ValueError("Unknown scientific check type")
if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as err:
        print(str(err), file=sys.stderr)
        raise SystemExit(1)
