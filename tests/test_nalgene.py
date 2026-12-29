import json
import random
from pathlib import Path

import pytest

from nalgene import GrammarError, fix_sentence, generate, load_grammar, parse_string, tokenizeLeaf
from nalgene.cli import main

EXAMPLES = Path(__file__).parent.parent / "examples"


def grammar(source):
    parsed = parse_string(".", source)
    parsed.map_leaves(tokenizeLeaf)
    return parsed


def sample(g, n=300, **kwargs):
    rng = random.Random(0)
    return [generate(g, rng=rng, **kwargs) for _ in range(n)]


@pytest.mark.parametrize("name", ["hello", "iot", "restaurant", "sentiment", "weather"])
def test_examples_generate(name):
    for sentence, tree in sample(load_grammar(EXAMPLES / f"{name}.nlg")):
        assert sentence
        assert tree.key == "%"


def test_positions_match_words():
    g = grammar("%\n    ~hi? go to $place\n\n~hi\n    oh hello\n\n$place\n    new york\n    rome\n")
    for sentence, tree in sample(g):
        (place,) = tree.children
        start, end, length = place.position
        words = sentence.split()[start : end + 1]
        assert " ".join(words) == place.value
        assert len(words) == length


def test_recursive_phrases_are_completed():
    for start, source in [("%", "%\n    a % b\n    x\n"), ("%p", "%\n    %p\n\n%p\n    a %p b\n    x\n")]:
        depths = set()
        for sentence, tree in sample(grammar(source), entry=start):
            depth = sentence.count("a")
            assert sentence.split() == ["a"] * depth + ["x"] + ["b"] * depth
            for _ in range(depth):
                (tree,) = tree.children
                assert tree.key == start
            assert tree.is_leaf
            depths.add(depth)
        assert {0, 1, 2, 3} <= depths


def test_optional_recursion_to_the_start_phrase():
    assert {"a", "a a", "a a a"} <= {s for s, _ in sample(grammar("%\n    a %?\n"))}


def test_passthrough_adds_children_to_parent():
    g = grammar("%\n    %command\n\n%command=\n    %time\n\n%time\n    what time is it\n")
    _, tree = generate(g)
    assert [child.key for child in tree] == ["%time"]


def test_refs_leave_words_out_of_tree():
    g = grammar("%\n    @office\n\n@office\n    the office\n")
    sentence, tree = generate(g)
    assert sentence == "the office"
    assert tree["@office"].children == []


def test_value_categories():
    g = grammar("%\n    $location\n\n$location\n    city\n        tokyo\n    state\n        texas\n")
    keys = {tree.children[0].key: sentence for sentence, tree in sample(g)}
    assert keys == {"$location.city": "tokyo", "$location.state": "texas"}


def test_tabs_indent_like_four_spaces():
    g = grammar("%\n    %a\n\t%b\n\n%a\n    one\n\n%b\n\ttwo\n")
    assert {sentence for sentence, _ in sample(g)} == {"one", "two"}


def test_punctuation_is_not_an_optional_token():
    assert {s for s, _ in sample(grammar("%\n    really ?\n"))} == {"really ?"}


def test_question_mark_stays_on_plain_words():
    assert {s for s, _ in sample(grammar("%\n    how are you?\n"))} == {"how are you?"}


@pytest.mark.parametrize("kind", "~$%@")
def test_names_can_be_optional(kind):
    g = grammar(f"%\n    a {kind}x? b\n\n{kind}x\n    hi\n")
    assert {s for s, _ in sample(g)} == {"a b", "a hi b"}


def test_nothing_left_after_optional_tokens():
    g = grammar("%\n    %greet\n\n%greet\n    ~hi?\n\n~hi\n    hi\n")
    assert {s for s, _ in sample(g)} == {"", "hi"}


def test_greater_than_sign_is_a_word():
    g = grammar("%\n    $sign\n\n$sign\n    >\n")
    sentence, tree = generate(g)
    assert sentence == tree["$sign"].value == ">"


@pytest.mark.parametrize("line, value", [("~big tokyo", "greater tokyo"), ("~big", "greater")])
def test_synonyms_in_value_categories(line, value):
    g = grammar(f"%\n    $place\n\n$place\n    city\n        {line}\n\n~big\n    greater\n")
    sentence, tree = generate(g)
    assert sentence == value
    assert tree.to_json()["children"] == [
        {"key": "$place.city", "position": (0, len(value.split()) - 1, len(value.split())),
         "children": value.split()}
    ]


def test_equals_sign_stays_on_words():
    for line in ["x= 5", "5 =x=", "x=", "%n and x="]:
        g = grammar(f"%\n    {line}\n\n%n\n    n\n")
        assert generate(g)[0] == line.replace("%", "")


def test_passthrough_value_category():
    g = grammar("%\n    $place.city\n\n$place\n    city=\n        $name\n\n$name\n    rome\n")
    _, tree = generate(g)
    assert [child.key for child in tree] == ["$name"]


def test_escapes():
    source = r"\# pay \$5 \@bob \~x \% you\? \$x? a\\b \n"
    g = grammar(f"%\n    $text\n\n$text\n    {source}\n")
    sentence, tree = generate(g)
    assert sentence == r"# pay $5 @bob ~x % you? $x? a\b \n"
    assert tree.to_json()["children"][0]["children"] == sentence.split()


def test_supplied_values_are_plain_words():
    g = grammar("%\n    $price\n\n$price\n    free\n")
    sentence, tree = generate(g, values={"$price": "$5 %off x= ~a?"})
    assert sentence == tree["$price"].value == "$5 %off x= ~a?"
    assert tree.to_json()["children"][0]["children"] == ["$5", "%off", "x=", "~a?"]


def test_supplied_values():
    g = load_grammar(EXAMPLES / "weather.nlg")
    for sentence, tree in sample(g, 20, entry="%getWeather", values={"$location": "new york"}):
        assert "new york" in sentence
        assert tree["$location"].value == "new york"


def test_undefined_token_is_named():
    with pytest.raises(GrammarError, match="%missing"):
        generate(grammar("%\n    %missing\n"))


def test_excess_indent_is_reported():
    with pytest.raises(GrammarError, match="Line 2"):
        parse_string(".", "%\n        too far\n")


def test_fix_sentence_keeps_names_capitalized():
    assert fix_sentence("how is Boston ?  good") == "How is Boston? Good."


def test_cli(capsys):
    args = [str(EXAMPLES / "weather.nlg"), "getWeather", "--location", "tokyo", "--json", "-n", "3"]
    main(args)
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(lines) == 3
    assert all("tokyo" in line["sentence"] for line in lines)


def test_cli_seed(capsys):
    args = [str(EXAMPLES / "iot.nlg"), "--seed", "1", "-n", "5"]
    main(args)
    first = capsys.readouterr().out
    main(args)
    assert capsys.readouterr().out == first


def test_cli_input_file(tmp_path, capsys):
    path = tmp_path / "command.json"
    path.write_text(json.dumps({"entry": "%getWeather", "values": {"$location": "rome"}}))
    main([str(EXAMPLES / "weather.nlg"), "--input", str(path)])
    assert "rome" in capsys.readouterr().out
