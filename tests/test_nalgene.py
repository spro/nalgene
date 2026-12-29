import io
import json
import random
import subprocess
import sys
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


def test_example_values():
    numbers = load_grammar(EXAMPLES / "numbers.nlg")["$number"]
    assert [seq.value for seq in numbers] == [*"0123456789", "$number $number"]
    assert "San Francisco" in {seq.value for seq in load_grammar(EXAMPLES / "locations.nlg")["$location.city"]}
    assert not any("the the" in s for s, _ in sample(load_grammar(EXAMPLES / "iot.nlg"), 2000))


def test_readme_trees_are_balanced():
    blocks = (EXAMPLES.parent / "README.md").read_text().split("```")[1::2]
    trees = [block for block in blocks if "( %" in block]
    assert trees
    for tree in trees:
        assert tree.count("(") == tree.count(")")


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


PLACES = "%\n    $place.city\n\n$place\n    city\n        rome\n    state\n        ohio\n"


@pytest.mark.parametrize(
    "name, hint",
    [
        ("$plcae.city", r"Did you mean \$place.city\?"),
        ("$place", r"Did you mean \$place.city\?"),
        ("place.city", r"Did you mean \$place.city\?"),
        ("$unrelated", r"uses \$unrelated$"),
    ],
)
def test_unused_value_names_are_reported(name, hint):
    with pytest.raises(GrammarError, match=hint):
        generate(grammar(PLACES), values={name: "oslo"})


def test_unused_category_is_reported():
    g = grammar(PLACES.replace("$place.city", "$place"))
    with pytest.raises(GrammarError, match=r"Did you mean \$place\?"):
        generate(g, values={"$place.city": "oslo"})


def test_supplied_optional_value():
    g = grammar("%\n    in $place?\n\n$place\n    rome\n")
    assert {s for s, _ in sample(g, values={"$place": "oslo"})} == {"in", "in oslo"}


@pytest.mark.parametrize("value", [None, True, ["oslo"]])
def test_supplied_value_must_be_text(value):
    with pytest.raises(GrammarError, match="must be text or a number"):
        generate(grammar(PLACES), values={"$place.city": value})


@pytest.mark.parametrize(
    "source, loop",
    [
        ("%\n    %a\n\n%a\n    x %a\n", "%a > %a"),
        ("%\n    %a\n\n%a\n    %b\n\n%b\n    %a y\n", "(%a > %b > %a|%b > %a > %b)"),
        ("%\n    %\n", "% > %"),
        ("$x\n    city\n        $x\n", "city > [$]x > city|[$]x > city > [$]x"),
    ],
)
def test_endless_recursion_is_reported(source, loop):
    with pytest.raises(GrammarError, match=f"recursion: ({loop})\\. "):
        generate(grammar(source), entry=source.split()[0])


def test_undefined_token_is_named():
    with pytest.raises(GrammarError, match="%missing"):
        generate(grammar("%\n    %missing\n"))


def test_excess_indent_is_reported():
    with pytest.raises(GrammarError, match="Line 2"):
        parse_string(".", "%\n        too far\n")


def write_files(folder, **files):
    for name, source in files.items():
        path = folder / f"{name.replace('__', '/')}.nlg"
        path.parent.mkdir(exist_ok=True)
        path.write_text(source)
    return folder / "main.nlg"


@pytest.mark.parametrize("width", [1, 2, 3, 4])
def test_indent_widths(width):
    indent = " " * width
    source = f"%\n{indent}$place\n\n$place\n{indent}city\n{indent * 2}rome\n{indent}state\n{indent * 2}ohio\n"
    keys = {(s, tree.children[0].key) for s, tree in sample(grammar(source))}
    assert keys == {("rome", "$place.city"), ("ohio", "$place.state")}


@pytest.mark.parametrize("line", ["   three", "\ttab", "      too far"])
def test_inconsistent_indent_is_reported(line):
    with pytest.raises(GrammarError, match="Line 3 is indented"):
        parse_string(".", f"%\n  two\n{line}\n")


def test_empty_definition_is_reported(tmp_path):
    with pytest.raises(GrammarError, match="Line 4: %a has nothing"):
        parse_string(".", "%\n    %a\n\n%a\n# comment\n\n%b\n    b\n")
    main_file = write_files(tmp_path, main="@import a.nlg\n%\n    %a\n", a="%a\n")
    with pytest.raises(GrammarError, match="a.nlg, line 1: %a has nothing"):
        load_grammar(main_file)


@pytest.mark.parametrize("again", ["%a", "%a="])
def test_duplicate_definition_is_reported(again):
    with pytest.raises(GrammarError, match=r"Line 7: %a is already defined \(Line 4\)"):
        parse_string(".", f"%\n    %a\n\n%a\n    one\n\n{again}\n    two\n")


def test_duplicate_category_is_reported():
    with pytest.raises(GrammarError, match=r"Line 4: city is already defined \(Line 2\)"):
        parse_string(".", "$place\n    city\n        rome\n    city\n        oslo\n")


def test_repeated_sequences_are_allowed():
    assert {s for s, _ in sample(grammar("%\n    a\n    a\n    b\n"))} == {"a", "b"}


def test_duplicate_across_imports_is_reported(tmp_path):
    main_file = write_files(
        tmp_path, main="@import a.nlg\n%\n    %a\n\n%a\n    two\n", a="%a\n    one\n"
    )
    with pytest.raises(GrammarError, match=r"main.nlg, line 5: %a .* \(.*a.nlg, line 1\)"):
        load_grammar(main_file)


def test_file_imported_twice_is_read_once(tmp_path):
    main_file = write_files(
        tmp_path,
        main="@import a.nlg\n@import b.nlg\n%\n    %a %b\n",
        a="@import c.nlg\n%a\n    %c\n",
        b="@import c.nlg\n%b\n    %c\n",
        c="%c\n    x\n",
    )
    assert generate(main_file)[0] == "x x"


def test_imports_are_beside_the_importing_file(tmp_path):
    main_file = write_files(
        tmp_path,
        main="@import sub/a.nlg\n%\n    %a\n",
        sub__a="@import b.nlg\n%a\n    %b\n",
        sub__b="%b\n    right\n",
        b="%b\n    wrong\n",
    )
    assert generate(main_file)[0] == "right"


def test_circular_import_is_reported(tmp_path):
    main_file = write_files(
        tmp_path, main="@import a.nlg\n%\n    x\n", a="@import main.nlg\n%a\n    x\n"
    )
    with pytest.raises(GrammarError, match="Circular import: .*main.nlg imports .*a.nlg imports .*main.nlg"):
        load_grammar(main_file)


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


def test_cli_value_without_entry(capsys):
    main([str(EXAMPLES / "weather.nlg"), "--location", "oslo", "--seed", "1", "-n", "5"])
    assert capsys.readouterr().out.count("( $location") == 5
    main([str(EXAMPLES / "weather.nlg"), "--location=oslo", "getWeather"])
    assert "oslo" in capsys.readouterr().out


@pytest.mark.parametrize(
    "args, message",
    [
        (["weather.nlg", "--locaton", "oslo"], "uses --locaton. Did you mean --location?"),
        (["iot.nlg", "--location", "oslo"], "uses --location. Did you mean --location.city?"),
        (["weather.nlg", "--location"], "--location needs a value"),
        (["weather.nlg", "--location", "--json"], "--location needs a value"),
        (["weather.nlg", "getWeather", "extra"], "unrecognized arguments: extra"),
    ],
)
def test_cli_errors(args, message, capsys):
    with pytest.raises(SystemExit):
        main([str(EXAMPLES / args[0]), *args[1:]])
    assert message in capsys.readouterr().err


def run_with_input(monkeypatch, command):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(command)))
    main([str(EXAMPLES / "weather.nlg"), "--input", "-"])


def test_cli_input_nulls(monkeypatch, capsys):
    run_with_input(monkeypatch, {"entry": None, "values": None})
    assert "( $location" in capsys.readouterr().out


def test_cli_input_names_without_dollar_sign(monkeypatch, capsys):
    run_with_input(monkeypatch, {"values": {"location": "oslo"}})
    assert "oslo" in capsys.readouterr().out


@pytest.mark.parametrize(
    "command", [[], {"entry": 5}, {"values": ["oslo"]}, {"values": {"$location": None}}]
)
def test_cli_bad_input_is_reported(command, monkeypatch, capsys):
    with pytest.raises(SystemExit):
        run_with_input(monkeypatch, command)
    assert "must be" in capsys.readouterr().err


@pytest.mark.parametrize("n", ["1", "20000"])
def test_cli_stops_quietly_when_the_reader_does(n):
    args = [sys.executable, "-m", "nalgene", str(EXAMPLES / "iot.nlg"), "-n", n]
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        process.stdout.close()
        assert process.stderr.read() == b""
    assert process.returncode == 0
