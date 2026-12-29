import argparse
import json
import os
import random
import sys

from nalgene.generate import check_values, fix_sentence, generate
from nalgene.parse import GrammarError, load_grammar


OPTIONS = ("--help", "--seed", "--json", "--input")


def split_values(args):
    """Separate `--name value` and `--name=value` pairs from the other arguments.

    Returns `({"$name": "value"}, others)`. This comes before argparse, which
    would read the value after a name it doesn't know as the entry phrase.
    """
    values, others = {}, []
    args = list(args)
    while args:
        arg = args.pop(0)
        name, has_value, value = arg.partition("=")
        if arg == "--":
            return values, [*others, arg, *args]
        if not name.startswith("--") or name in OPTIONS:
            others.append(arg)
            continue
        if not has_value:
            if not args or args[0].startswith("--"):
                raise ValueError(f"{name} needs a value")
            value = args.pop(0)
        values["$" + name[2:]] = value
    return values, others


def read_command(file):
    """Read the entry and values from an `--input` file."""
    command = json.load(file)
    if not isinstance(command, dict):
        raise ValueError('the input must be a JSON object with "entry" and "values"')
    entry, values = command.get("entry") or "", command.get("values") or {}
    if not isinstance(entry, str):
        raise ValueError('"entry" in the input must be text')
    if not isinstance(values, dict):
        raise ValueError('"values" in the input must be an object of names and values')
    # The $ is optional, as it is on the command line
    values = {
        name if name.startswith(("$", "%", "~", "@")) else "$" + name: value
        for name, value in values.items()
    }
    return entry, values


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

    try:
        option_values, others = split_values(sys.argv[1:] if argv is None else argv)
    except ValueError as error:
        parser.error(str(error))
    args = parser.parse_args(others)

    try:
        input_entry, input_values = "", {}
        if args.input == "-":
            input_entry, input_values = read_command(sys.stdin)
        elif args.input:
            with open(args.input, encoding="utf-8") as f:
                input_entry, input_values = read_command(f)

        entry = args.entry or input_entry or "%"
        if not entry.startswith("%"):
            entry = "%" + entry

        grammar = load_grammar(args.grammar)
        check_values(grammar, option_values, label=lambda name: "--" + name.lstrip("$"))
        values = {**input_values, **option_values}
        rng = random.Random(args.seed)
        for _ in range(args.n):
            sentence, tree = generate(grammar, entry, values, rng)
            if args.json:
                print(json.dumps({"sentence": sentence, "tree": tree.to_json()}))
            else:
                print(">", fix_sentence(sentence))
                print(tree)
        sys.stdout.flush()
    except BrokenPipeError:
        # Whatever was reading the output, e.g. head, has seen enough. Python
        # flushes once more on exit, so give it somewhere to write to.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except (GrammarError, OSError, ValueError) as error:
        parser.error(str(error))
