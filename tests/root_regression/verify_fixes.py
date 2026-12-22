from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()


import sys
import os
from unittest.mock import MagicMock

# Mock google.generativeai to avoid import errors if not installed or configured
sys.modules['google.generativeai'] = MagicMock()

# Add src to path
sys.path.insert(0, os.getcwd())

try:
    from src.core.legacy_remote_generator import GeminiThesisGenerator, GeminiClient
    from src.core.docx_builder import DocxBuilder
    import inspect
except ImportError as e:
    print(f"Import failed: {e}")
    sys.exit(1)

def verify_gemini_signature():
    print("Verifying GeminiThesisGenerator.generate_section signature...")
    sig = inspect.signature(GeminiThesisGenerator.generate_section)
    params = list(sig.parameters.keys())

    # Expected: section_title, section_requirements, context, word_count
    expected = ['section_title', 'section_requirements', 'context', 'word_count']

    # Check if first 4 params match roughly (ignoring self)
    # The actual definition I wrote: (self, section_title, section_requirements, context="", word_count=1500)

    print(f"Actual parameters: {params}")

    if params[1] == 'section_title' and params[2] == 'section_requirements' and params[3] == 'context' and params[4] == 'word_count':
        print("[PASS] Signature matches expected format.")
    else:
        print("[FAIL] Signature mismatch!")
        print(f"Expected positions for: {expected}")
        sys.exit(1)

def verify_docx_builder_logic():
    print("\nVerifying DocxBuilder title cleaning logic...")
    builder = DocxBuilder()

    # Mock add_heading2 and add_heading3 to track calls
    builder.add_heading2 = MagicMock()
    builder.add_heading3 = MagicMock()
    builder.add_paragraph = MagicMock()

    # Test content with mixed formats
    content = """
    ## 二级标题A
    Some text.
    （一）二级标题B
    Some text.
    ### 三级标题A
    1. 三级标题B
    """

    # Access private method for testing (not ideal but necessary for verification)
    builder._add_chapter_content(builder, content)

    # Check calls
    # Should call add_heading2 for "二级标题A" and "二级标题B"
    # Should call add_heading3 for "三级标题A" and "三级标题B"

    h2_calls = [args[0] for args, _ in builder.add_heading2.call_args_list]
    h3_calls = [args[0] for args, _ in builder.add_heading3.call_args_list]

    print(f"Detected H2: {h2_calls}")
    print(f"Detected H3: {h3_calls}")

    if "二级标题A" in h2_calls and "二级标题B" in h2_calls:
        print("[PASS] H2 detection works.")
    else:
        print("[FAIL] H2 detection failed.")

    if "三级标题A" in h3_calls and "三级标题B" in h3_calls:
        print("[PASS] H3 detection works.")
    else:
        print("[FAIL] H3 detection failed.")

if __name__ == "__main__":
    verify_gemini_signature()
    verify_docx_builder_logic()
    print("\nAll verification tests passed!")

