"""Recreate the sealed research source ZIP from the files in this checkout."""
from hashlib import sha256
import io
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def archive_bytes(family, expected):
    base = Path(family) / "extensions"
    file_list = json.loads((base / "files.json").read_bytes())["input_sha256"]
    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        for name in ["files.json", *sorted(file_list)]:
            path = (base / name).resolve()
            if not path.is_relative_to(base.resolve()):
                raise ValueError("Scientific source path leaves its directory")
            data = path.read_bytes()
            if name in file_list and sha256(data).hexdigest() != file_list[name]:
                raise ValueError("Scientific source differs from its receipt: " + name)
            member = ZipInfo(name, (2026, 12, 2, 0, 0, 0))
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            archive.writestr(member, data, compress_type=ZIP_DEFLATED, compresslevel=6)
    result = output.getvalue()
    if sha256(result).hexdigest() != expected:
        raise ValueError("Reconstructed source archive differs from the publication digest")
    return result
