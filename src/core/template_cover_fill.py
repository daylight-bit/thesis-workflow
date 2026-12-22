"""只回填模板已标注的封面值单元格，不新建表格或修改网格。"""
from copy import deepcopy
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


def fill_cover_table(template_table, values):
    table = deepcopy(template_table)
    filled = set()
    candidates = {}
    for row in table.iter(qn("w:tr")):
        cells = row.findall(qn("w:tc"))
        for index, cell in enumerate(cells[:-1]):
            if cell.find(qn("w:tbl")) is not None:
                continue
            label = "".join("".join(node.text or "" for node in cell.iter(qn("w:t"))).split()).rstrip("：:")
            if label in values:
                depth = sum(parent.tag == qn("w:tbl") for parent in cell.iterancestors())
                candidates.setdefault(label, []).append((depth, cells[index + 1]))
    targets = {}
    for label, matches in candidates.items():
        # 官方封面外层保留了页宽之外的旧标签；真正填写区在嵌套表内。
        # 只能回填最深的唯一字段，不能把长题目同时塞入外层窄单元格。
        depth = max(item[0] for item in matches)
        selected = [cell for level, cell in matches if level == depth]
        if len(selected) != 1:
            raise ValueError(f"封面字段映射不唯一：{label}")
        targets[label] = selected[0]
    for row in table.iter(qn("w:tr")):
        cells = row.findall(qn("w:tc"))
        for index, cell in enumerate(cells[:-1]):
            # 外层容器不作为字段，避免把嵌套表里的多个标签当成一个标签。
            if cell.find(qn("w:tbl")) is not None:
                continue
            label = "".join(
                node.text or "" for node in cell.iter(qn("w:t")))
            label = "".join(label.split()).rstrip("：:")
            if label not in values:
                continue
            target = cells[index + 1]
            if target is not targets.get(label):
                continue
            if target.find(qn("w:tbl")) is not None:
                raise ValueError(f"封面字段映射指向表格容器：{label}")
            paragraphs = target.findall(qn("w:p"))
            if not paragraphs:
                raise ValueError(f"封面字段没有模板段落：{label}")
            paragraph = paragraphs[0]
            run = paragraph.find(qn("w:r"))
            prototype = deepcopy(run.find(qn("w:rPr"))) if run is not None and run.find(qn("w:rPr")) is not None else None
            if prototype is None:
                ppr = paragraph.find(qn("w:pPr"))
                if ppr is not None and ppr.find(qn("w:rPr")) is not None:
                    prototype = deepcopy(ppr.find(qn("w:rPr")))
            for p in paragraphs:
                for child in list(p):
                    if child.tag != qn("w:pPr"):
                        p.remove(child)
            new_run = OxmlElement("w:r")
            if prototype is not None:
                new_run.append(prototype)
            text = OxmlElement("w:t")
            text.text = str(values[label] or "")
            new_run.append(text)
            paragraph.append(new_run)
            filled.add(label)
    missing = {"题目", "姓名", "学号", "专业", "指导教师"} - filled
    if missing:
        raise ValueError("模板缺少可回填的封面字段：" + "、".join(sorted(missing)))
    return table
