import argparse
import json
import random
import sys

from nalgene.generate import fix_sentence, generate
from nalgene.parse import GrammarError, load_grammar


def parse_values(args):
    """Read `--name value` and `--name=value` pairs into `{"$name": "value"}`."""
    values = {}
    args = list(args)
    while args:
        name = args.pop(0)
        if not name.startswith("--") or len(name) == 2:
            raise ValueError(f"unexpected argument {name}")
        name, has_value, value = name[2:].partition("=")
        if not has_value:
            if not args:
                raise ValueError(f"--{name} needs a value")
            value = args.pop(0)
        values["$" + name] = value
    return values


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="nalgene",
        description="Generate sentences and their parse trees from a grammar file.",
        epilog="Set a value with --name value, e.g. --location tokyo for $location.",
        allow_abbrev=False,
    )
    parser.add_argument("grammar", help="path to a .nlg file")
    parser.add_argument("entry", nargs="?", help="phrase to start from (default: %%)")
    parser.add_argument("-n", type=int, default=1, help="number of examples")
    parser.add_argument("--seed", type=int, help="make the output reproducible")
    parser.add_argument("--json", action="store_true", help="print one JSON object per line")
    parser.add_argument(
        "--input", help='JSON file with "entry" and "values" ("-" reads standard input)'
    )
    args, rest = parser.parse_known_args(argv)

    try:
        command = {}
        if args.input == "-":
            command = json.load(sys.stdin)
        elif args.input:
            with open(args.input, encoding="utf-8") as f:
                command = json.load(f)

        entry = args.entry or command.get("entry") or "%"
        if not entry.startswith("%"):
            entry = "%" + entry
        values = {**command.get("values", {}), **parse_values(rest)}

        grammar = load_grammar(args.grammar)
        rng = random.Random(args.seed)
        for _ in range(args.n):
            sentence, tree = generate(grammar, entry, values, rng)
            if args.json:
                print(json.dumps({"sentence": sentence, "tree": tree.to_json()}))
            else:
                print(">", fix_sentence(sentence))
                print(tree)
    except (GrammarError, OSError, ValueError) as error:
        parser.error(str(error))
