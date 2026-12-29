import os
import re

from nalgene.node import Node

SHIFT_WIDTH = 4


class GrammarError(Exception):
    """The grammar file is malformed or refers to something it doesn't define."""


def parse_string(base_dir, string):
    """Parse grammar source into a tree of nodes, nested by indentation.

    `base_dir` is where `@import` looks for files.
    """
    root = Node("")
    # The last node seen at each depth; the root sits above depth 0
    path = [root]

    for line_number, line in enumerate(string.splitlines(), 1):
        # A tab counts as one level, the same as four spaces
        line = line.expandtabs(SHIFT_WIDTH)
        text = line.strip()
        if not text or text.startswith("#"):
            continue

        depth = (len(line) - len(line.lstrip(" "))) // SHIFT_WIDTH

        if depth == 0 and text.startswith("@import "):
            for child in parse_file(base_dir, text.split()[1]):
                root.add(child)
            continue

        if depth >= len(path):
            raise GrammarError(f"Line {line_number} is indented too far: {text!r}")

        node = Node(text)
        path[depth].add(node)
        path[depth + 1 :] = [node]

    return root


def parse_file(base_dir, filename):
    with open(os.path.join(base_dir, filename), encoding="utf-8") as f:
        return parse_string(base_dir, f.read())


def tokenizeLeaf(node):
    """Turn a leaf holding a whole line into a sequence of token nodes."""
    tokens = node.key.split()
    node.type = "seq"
    node.key = "seq"
    for token in tokens:
        node.add(token)


def load_grammar(path):
    """Parse a grammar file and split its sequences, ready to generate from."""
    base_dir, filename = os.path.split(os.path.abspath(path))
    grammar = parse_file(base_dir, filename)
    grammar.map_leaves(tokenizeLeaf)
    return grammar
