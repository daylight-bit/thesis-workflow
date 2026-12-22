
import os
import sys
import re
from docx import Document
from collections import Counter

# Path setup
template_path = r"E:\paper\work\thesis-workflow-new-2026-2-5\thesis-workflow-new-2026-1-29\templates\guokaida_template.docx"
generated_path = r"E:\paper\work\thesis-workflow-new-2026-2-5\thesis-workflow-new-2026-1-29\output\陈虹捷\2445001250546_陈虹捷_学前教育_古镇文化资源融入幼儿语言教育活动的实施效果评估_以贺州市昭平县黄姚镇中心幼儿园为例_162958.docx"

def analyze_docx(path, label):
    print(f"\n{'='*20} Analyzing {label} {'='*20}")
    if not os.path.exists(path):
        print(f"[ERROR] File not found: {path}")
        return None

    try:
        doc = Document(path)
    except Exception as e:
        print(f"[ERROR] Failed to load docx: {e}")
        return None

    # 1. Basic Stats
    full_text = "\n".join([p.text for p in doc.paragraphs])
    word_count = len(re.sub(r'\s+', '', full_text))
    print(f"Total Word Count (approx chars): {word_count}")

    # 2. Heading Analysis
    headings = []
    heading_styles = Counter()

    for p in doc.paragraphs:
        if p.style.name.startswith('Heading') or '标题' in p.style.name:
            headings.append((p.style.name, p.text[:50]))
            heading_styles[p.style.name] += 1
        # Also check for manual formatting that looks like headings
        elif re.match(r'^[一二三四五六七八九十]+、', p.text.strip()):
            headings.append(('(Manual H1)', p.text[:50]))
        elif re.match(r'^（[一二三四五六七八九十]+）', p.text.strip()):
            headings.append(('(Manual H2)', p.text[:50]))

    print("\n--- Heading Structure ---")
    if not headings:
        print("No headings detected!")
    else:
        for style, text in headings[:15]:  # Show first 15
            print(f"[{style}] {text}")
        if len(headings) > 15:
            print(f"... and {len(headings)-15} more.")

    print("\n--- Style Usage ---")
    for style, count in heading_styles.items():
        print(f"{style}: {count}")

    # 3. Markdown Artifacts Check
    artifacts = {
        '**Bold**': len(re.findall(r'\*\*.+?\*\*', full_text)),
        '## Heading': len(re.findall(r'^##\s', full_text, re.MULTILINE)),
        '### Heading': len(re.findall(r'^###\s', full_text, re.MULTILINE)),
        'Markdown List': len(re.findall(r'^\s*-\s', full_text, re.MULTILINE)),
        'Raw (一)': len(re.findall(r'^（[一二三四五六七八九十]+）', full_text, re.MULTILINE))
    }

    print("\n--- Artifacts/Issues Check ---")
    has_issues = False
    for name, count in artifacts.items():
        if count > 0:
            print(f"[WARN] Found {count} instances of {name}")
            has_issues = True
    if not has_issues:
        print("No obvious markdown artifacts found.")

    return doc

print("Starting Audit...")
analyze_docx(template_path, "TEMPLATE (Standard)")
analyze_docx(generated_path, "GENERATED THESIS")
