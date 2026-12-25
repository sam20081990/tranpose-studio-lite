import pytest

import make_lite_public as mlp

# Built from pieces so the Lite copy of this file keeps its test data intact.
M = "PRO" + "-ONLY"


def test_strip_blocks_and_lite_lines():
    src = ("a = 1\n"
           f"# >>> {M}\n"
           "secret = 2\n"
           f"# <<< {M}\n"
           "    # LITE-ONLY: b = 3\n"
           f"REM >>> {M}\n"
           "pip install openvino\n"
           f"REM <<< {M}\n"
           "REM LITE-ONLY: echo lite\n")
    out = mlp.strip_text(src)
    assert out == "a = 1\n    b = 3\necho lite\n"


def test_unclosed_block_is_an_error():
    with pytest.raises(mlp.StripError):
        mlp.strip_text(f"# >>> {M}\nx = 1\n")


def test_stray_end_is_an_error():
    with pytest.raises(mlp.StripError):
        mlp.strip_text(f"# <<< {M}\n")


def test_generate_lite_source(tmp_path):
    out = tmp_path / "lite"
    mlp.generate(out)          # raises if any Pro code or file survives, or anything fails to compile
    assert (out / "app" / "main.py").exists()
    assert not (out / "app" / "licensing.py").exists()
    assert "EDITION = LITE" in (out / "app" / "edition.py").read_text(encoding="utf-8")
    conv = (out / "app" / "converter.py").read_text(encoding="utf-8")
    assert '"flac"]' not in conv and "-c:a\", \"flac" not in conv
