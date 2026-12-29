"""通过独立 CLI 进程复测上轮 MP4，与已归档的文件哈希对照。"""
import csv
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    archive = ROOT / "results/stage4_aac/20261229_174004_931841"
    run = ROOT / "results/stage4_registry" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    run.mkdir(parents=True)
    db = run / "works.sqlite3"
    events = []

    def call(*args, code=0):
        proc = subprocess.run([sys.executable, "-X", "utf8", ROOT / "scripts/copyright_registry.py",
                               "--db", db, *args], capture_output=True, encoding="utf-8")
        if proc.returncode != code:
            raise RuntimeError(proc.stderr or proc.stdout)
        result = json.loads(proc.stdout)
        events.append(dict(args=list(map(str, args)), exit_code=code, result=result))
        return result

    records = {}
    for identifier, source in [("MUSIC001", "example"), ("MUSIC003", "Alarm05")]:
        records[identifier] = call("register", identifier, "--title", source + " 测试作品",
                                   "--holder", "实验占位持有人", "--source-name", source + ".wav",
                                   "--notes", "测试用登记资料")
    duplicate = call("register", "MUSIC001", "--title", "替换名称", "--holder", "另一持有人",
                     "--source-name", "other.wav", code=2)
    assert duplicate["status"] == "duplicate"
    assert call("lookup", "MUSIC001")["record"] == records["MUSIC001"]
    assert call("list") == list(records.values())
    assert call("lookup", "MUSIC002")["status"] == "unregistered"
    rows = []
    with (archive / "trials.csv").open(encoding="utf-8-sig") as stream:
        for prior in csv.DictReader(stream):
            if prior["route"] != "MP4":
                continue
            media = archive / prior["source"] / prior["kind"] / "export.mp4"
            assert hashlib.sha256(media.read_bytes()).hexdigest() == prior["media_sha256"]
            result = call("detect", media)
            expected = prior["expected"] or None
            status = "not_detected" if expected is None else (
                "registered" if expected in records else "unregistered")
            assert result["status"] == status and result["copyright_id"] == expected
            assert result["record"] == records.get(expected)
            rows.append(dict(source=prior["source"], kind=prior["kind"], expected=status,
                             actual=result["status"], recovered=result["copyright_id"],
                             method=result["method"], sha256=prior["media_sha256"]))
    assert len(rows) == 8
    with (run / "trials.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    (run / "events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8")
    print(run)


if __name__ == "__main__":
    main()
