"""隔离本次已确认的临时生成旁路和失败交付物，保留原字节及迁移清单。"""
import hashlib
import json
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]


def main():
    batch = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive = ROOT / "archive" / "legacy_scripts" / batch
    archive.mkdir(parents=True, exist_ok=False)
    records = []
    scripts = [
        "_runtime/rebuild_xuehai_clean.py",
        "_runtime/rebuild_xuehai_from_template.py",
        "_runtime/build_xuehai_draft.py",
        "_runtime/repair_panhan_toc.py",
        "scripts/build_panhan_accounting_proposal.py",
        "scripts/build_qinyongming_proposal.py",
    ]
    for relative in scripts:
        source = (ROOT / relative).resolve()
        if not source.is_file():
            continue
        target = archive / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        source.rename(target)
        records.append({"source": str(source), "target": str(target),
                        "sha256": digest, "reason": "临时生成旁路不进入默认流程"})
    student = ROOT / "output" / "薛海华"
    for name in [
        "2545001202050_薛海华_土木工程_桂平市农村公路提升改造工程施工质量管理研究（论文初稿）.docx",
        "2545001202050_薛海华_土木工程_桂平市农村公路提升改造工程施工质量管理研究（论文初稿-重建）.docx",
        "2545001202050_薛海华_土木工程_桂平市农村公路提升改造工程施工质量管理研究（论文初稿-终稿格式）.docx",
    ]:
        source = student / name
        if not source.exists():
            continue
        target = student / "_artifacts" / "blocked_drafts" / batch / name
        target.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        try:
            source.rename(target)
            records.append({"source": str(source), "target": str(target), "sha256": digest,
                            "reason": "既有文件未通过验收，撤回错误交付标记"})
        except PermissionError:
            records.append({"source": str(source), "sha256": digest,
                            "error": "文件被占用，未移动，仍不合格"})
    (archive / "migration_manifest.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"archive": str(archive), "moved": sum("target" in x for x in records),
                      "locked": [x["source"] for x in records if "error" in x]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
