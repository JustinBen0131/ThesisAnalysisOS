"""Repeat the published four-job coin-toss study with Python 3.9 or later.

Unpack the two files into one directory and run python3 replay.py.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys

SEED = 120106
TOSSES = 20
SETS_PER_JOB = 2048
JOBS = 4
CHANCE = 2 ** 32 // 4
METHOD = "shake256-per-replicate-u32be-v1"

def digest(data):
    return hashlib.sha256(data).hexdigest()

def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")

def job_counts(start, stop):
    counts = [0] * (TOSSES + 1)
    for sample in range(start, stop):
        key = b"TAOS-binomial-1\0" + struct.pack(">II", SEED, sample)
        words = struct.unpack(">20I", hashlib.shake_256(key).digest(4 * TOSSES))
        counts[sum(word < CHANCE for word in words)] += 1
    return counts

def replay(record):
    native = (record.get("format") == "taos.example.compute-receipt.v1"
              and record.get("source") == "retained-aws-batch-pilot")
    if record.get("format") != "taos.example.binomial-result.v1" and not native:
        raise ValueError("Choose the published numerical result or the recorded AWS Batch receipt.")
    result = record["calculation"]
    total = [0] * (TOSSES + 1)
    files = []
    for job in range(JOBS):
        first = job * SETS_PER_JOB
        last = first + SETS_PER_JOB
        bins = job_counts(first, last)
        total = [a + b for a, b in zip(total, bins)]
        # Recreate the data format of the original output to check its recorded bytes.
        output = dict(format="taos.example.binomial-shard.v1", method=METHOD,
                      planSha256=result["planSha256"], workerSha256=result["workerSha256"],
                      index=job, start=first, stop=last, histogram=bins)
        checksum = digest(encoded({"result": output, "resultSha256": digest(encoded(output))}))
        files.append(dict(index=job, start=first, stop=last, fileSha256=checksum))
    if result["shards"] != files:
        raise ValueError("The four reproduced output hashes differ from the saved job records.")
    combined = digest(encoded(total))
    if (result["replicates"] != sum(total) or result["bins"] != total or result["histogramSha256"] != combined):
        raise ValueError("The reproduced counts differ from the saved histogram.")
    for job in files:
        print(f'Job {job["index"] + 1}  {job["fileSha256"]}')
    print(f'{sum(total):,} sets reproduced. All four file hashes and the combined histogram match.')
    print(f'Histogram SHA-256  {combined}')

if __name__ == "__main__":
    try:
        if len(sys.argv) > 2:
            raise ValueError("Run python3 replay.py or python3 replay.py path/to/receipt.json.")
        path = Path(sys.argv[1]) if len(sys.argv) == 2 else Path(__file__).with_name("receipt.json")
        replay(json.loads(path.read_bytes()))
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(str(error))
