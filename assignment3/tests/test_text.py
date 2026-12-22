"""Direction marks around English tokens, and the size estimate."""

from deckgen.text import LRM, RLM, lines_needed, plain, spans


def code_spans(text):
    return [plain(piece) for piece, is_code in spans(text) if is_code]


def test_code_tokens_are_found_and_wrapped():
    text = "הכלי @tool, search_catalog(), `StateGraph`, SKILL.md, /skills/ ו-add_node."
    assert code_spans(text) == ["@tool", "search_catalog()", "StateGraph", "/skills/", "add_node"]
    assert all(piece.startswith(RLM + LRM) and piece.endswith(LRM + RLM) for piece, is_code in spans(text) if is_code)


def test_visible_text_is_unchanged():
    text = "מחזיר `tool_calls`; ואז __start__ ו-(LangGraph) 20-24."
    assert plain("".join(piece for piece, _ in spans(text))) == text.replace("`", "")


def test_line_estimate():
    assert lines_needed([("שלום", 20, False, False)], 400) == 1
    assert lines_needed([("שלום עולם " * 20, 20, False, False)], 400) > 3
    assert lines_needed([("x" * 100, 14, False, True)], 420) == 3


def test_urls_and_suffixed_names_are_one_token():
    assert code_spans("ראו https://docs.x.com/a_b/ וגם node_name-1 ו-outline_v1.json.") == [
        "https://docs.x.com/a_b/",
        "node_name-1",
        "outline_v1.json",
    ]


def test_english_only_text_reads_left_to_right():
    assert RLM not in "".join(piece for piece, _ in spans("LangGraph StateGraph.compile() method"))


def test_a_numbered_english_label_keeps_its_number_on_the_right():
    assert spans("\u200f2. outline")[0][0].startswith("\u200f")
    assert plain("\u200f2. outline") == "2. outline"
