"""发布前校验当前 DOCX 的证据，不接受单独的通过字符串。"""
import hashlib
import json
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

_formal_session = ContextVar("formal_publication_session", default=False)


@contextmanager
def formal_publication_session():
    token = _formal_session.set(True)
    try:
        yield
    finally:
        _formal_session.reset(token)


def require_formal_session():
    if not _formal_session.get():
        raise RuntimeError("只能由 src.core.formal_entry 发起正式构建和发布。")


def require_publication_evidence(source, artifacts, *, proposal=False):
    require_formal_session()
    source, artifacts = Path(source).resolve(), Path(artifacts).resolve()
    digest = hashlib.sha256(source.read_bytes()).hexdigest()

    def read(name):
        try:
            value = json.loads((artifacts / name).read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                raise ValueError("报告必须是对象")
            return value
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"缺少有效验收证据：{name}") from exc

    verification = read("proposal_verification_report.json" if proposal else "docx_verification.json")
    if verification.get("overall_result") != "PASS":
        raise RuntimeError("结构验收失败，禁止发布。")
    if verification.get("source_sha256") != digest:
        raise RuntimeError("结构验收报告不属于当前 Word，禁止发布。")
    render = read("wps_render_validation.json") if proposal else read("render_validation.json").get("dual_render", {})
    if render.get("passed") is not True or render.get("source_sha256") != digest:
        raise RuntimeError("双渲染失败或证据不属于当前 Word，禁止发布。")
    if not render.get("wps", {}).get("success") or not render.get("libreoffice", {}).get("pdf_export_succeeded"):
        raise RuntimeError("缺少 WPS 或 LibreOffice 实际导出证据。")
    for backend, key in (("wps", "pdf_path"), ("libreoffice", "output_pdf_path")):
        evidence = render.get(backend, {})
        pdf = Path(evidence.get(key) or "")
        if not pdf.is_file() or hashlib.sha256(pdf.read_bytes()).hexdigest() != evidence.get("pdf_sha256"):
            raise RuntimeError(f"{backend} 渲染 PDF 缺失或哈希不一致。")
    if not proposal:
        citation = read("citation_alignment_report.json")
        if citation.get("passed") is not True or citation.get("source_sha256") != digest:
            raise RuntimeError("引用验收失败，禁止发布。")
        from .format_contract import verify_format_contract
        contract = read("format_contract.json")
        template = Path(contract.get("template_path", ""))
        if not template.is_file() or hashlib.sha256(template.read_bytes()).hexdigest() != contract.get("template_sha256"):
            raise RuntimeError("官方模板哈希缺失或发生变化。")
        if not verify_format_contract(source, contract).get("passed"):
            raise RuntimeError("当前 Word 不符合模板契约。")
    return {"schema_version": 1, "delivery_status": "formal_eligible",
            "source_sha256": digest, "source_docx": str(source)}
