from wizard.masking import mask_code


def test_python_mask_keeps_length_and_lines():
    src = 'x = "eval(1)"  # eval(2)\ny = eval(3)\n'
    masked = mask_code(src, ".py")
    assert len(masked) == len(src)
    assert masked.count("\n") == src.count("\n")
    assert masked.count("eval") == 1
    assert "y = eval(3)" in masked


def test_js_mask_block_comment_and_template():
    src = "/* eval(a)\n eval(b) */ const t = `eval(${c})`; eval(d);\n"
    masked = mask_code(src, ".js")
    assert masked.count("eval") == 1
    assert masked.count("\n") == src.count("\n")


def test_unparseable_python_falls_back_to_raw_text():
    src = 'x = """unterminated\n'
    assert mask_code(src, ".py") == src
