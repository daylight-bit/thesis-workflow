from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict


def _emit(payload: Dict[str, Any]) -> int:
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def _update_word_fields(docx_path: str) -> Dict[str, Any]:
    path = Path(docx_path).expanduser().resolve()
    if not path.exists():
        return {
            "available": False,
            "success": False,
            "backend": "word_com",
            "message": f"目标文档不存在：{path}",
        }

    try:
        import pythoncom
        import win32com.client
    except Exception as exc:
        return {
            "available": False,
            "success": False,
            "backend": "word_com",
            "message": f"Word COM 不可用：{type(exc).__name__}: {exc}",
        }

    word = None
    document = None
    try:
        pythoncom.CoInitialize()
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        document = word.Documents.Open(str(path), ReadOnly=False)
        document.Repaginate()
        try:
            document.Fields.Update()
        except Exception:
            pass
        try:
            for toc in document.TablesOfContents:
                toc.Update()
        except Exception:
            pass
        try:
            for section in document.Sections:
                for header in section.Headers:
                    try:
                        header.Range.Fields.Update()
                    except Exception:
                        pass
                for footer in section.Footers:
                    try:
                        footer.Range.Fields.Update()
                    except Exception:
                        pass
        except Exception:
            pass
        document.Repaginate()
        document.Save()
        return {
            "available": True,
            "success": True,
            "backend": "word_com",
            "message": "Word 字段更新完成。",
        }
    except Exception as exc:
        return {
            "available": True,
            "success": False,
            "backend": "word_com",
            "message": f"Word 字段更新失败：{type(exc).__name__}: {exc}",
        }
    finally:
        if document is not None:
            try:
                document.Close(SaveChanges=False)
            except Exception:
                pass
        if word is not None:
            try:
                word.Quit()
            except Exception:
                pass
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def _export_pdf_via_word_com(docx_path: str, output_dir: str) -> Dict[str, Any]:
    source_path = Path(docx_path).expanduser().resolve()
    resolved_output_dir = Path(output_dir).expanduser().resolve()
    resolved_output_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = resolved_output_dir / f"{source_path.stem}.pdf"
    if not source_path.exists():
        return {
            "available": False,
            "success": False,
            "backend": "word_com",
            "message": f"目标文档不存在：{source_path}",
            "pdf_path": "",
        }

    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore
    except Exception as exc:
        return {
            "available": False,
            "success": False,
            "backend": "word_com",
            "message": f"Word COM 不可用：{type(exc).__name__}: {exc}",
            "pdf_path": "",
        }

    word = None
    document = None
    try:
        pythoncom.CoInitialize()
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        document = word.Documents.Open(str(source_path))
        try:
            document.Repaginate()
        except Exception:
            pass
        try:
            document.Fields.Update()
        except Exception:
            pass
        try:
            for toc in document.TablesOfContents:
                toc.Update()
        except Exception:
            pass
        try:
            for section in document.Sections:
                for header in section.Headers:
                    try:
                        header.Range.Fields.Update()
                    except Exception:
                        pass
                for footer in section.Footers:
                    try:
                        footer.Range.Fields.Update()
                    except Exception:
                        pass
        except Exception:
            pass
        document.ExportAsFixedFormat(str(pdf_path), 17)
        return {
            "available": True,
            "success": pdf_path.exists(),
            "backend": "word_com",
            "message": "Word COM 导出 PDF 完成。" if pdf_path.exists() else "Word COM 未生成 PDF 文件。",
            "pdf_path": str(pdf_path) if pdf_path.exists() else "",
        }
    except Exception as exc:
        return {
            "available": True,
            "success": False,
            "backend": "word_com",
            "message": f"Word COM 导出 PDF 失败：{type(exc).__name__}: {exc}",
            "pdf_path": "",
        }
    finally:
        if document is not None:
            try:
                document.Close(False)
            except Exception:
                pass
        if word is not None:
            try:
                word.Quit()
            except Exception:
                pass
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Office 子进程工作器")
    parser.add_argument("action", choices=("update_word_fields", "export_pdf_via_word_com"))
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args(argv)

    if args.action == "update_word_fields":
        if len(args.paths) != 1:
            return _emit(
                {
                    "available": False,
                    "success": False,
                    "backend": "word_com",
                    "message": "update_word_fields 需要 1 个文档路径参数。",
                }
            )
        return _emit(_update_word_fields(args.paths[0]))

    if len(args.paths) != 2:
        return _emit(
            {
                "available": False,
                "success": False,
                "backend": "word_com",
                "message": "export_pdf_via_word_com 需要文档路径和输出目录两个参数。",
                "pdf_path": "",
            }
        )
    return _emit(_export_pdf_via_word_com(args.paths[0], args.paths[1]))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
