import os
import re

from nalgene.node import Node

TAB_WIDTH = 4


class GrammarError(Exception):
    """The grammar file is malformed or refers to something it doesn't define."""


def parse_string(base_dir, string):
    """Parse grammar source into a tree of nodes, nested by indentation.

    `base_dir` is where `@import` looks for files.
    """
    root = Node("")
    parse_into(root, base_dir, string, None, [], set())
    return root


def parse_file(base_dir, filename):
    root = Node("")
    parse_file_into(root, os.path.join(base_dir, filename), [], set())
    return root


def parse_file_into(root, path, importing, done):
    """Add a file's definitions to `root`.

    `importing` lists the files being read, each imported by the one before it.
    A file in `done` is already in `root`, so importing it again does nothing.
    """
    path = os.path.realpath(path)
    if path in done:
        return
    if path in importing:
        loop = [*importing[importing.index(path) :], path]
        raise GrammarError("Circular import: " + " imports ".join(loop))
    with open(path, encoding="utf-8") as f:
        parse_into(root, os.path.dirname(path), f.read(), path, [*importing, path], done)
    done.add(path)


def parse_into(root, base_dir, string, filename, importing, done):
    # The last node seen at each depth; the root sits above depth 0
    path = [root]
    definitions = []
    indent_width = None

    for line_number, line in enumerate(string.splitlines(), 1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        where = f"{filename}, line {line_number}" if filename else f"Line {line_number}"

        # A tab counts as one level, the same as four spaces
        margin = line[: len(line) - len(line.lstrip())]
        width = len(margin.expandtabs(TAB_WIDTH))
        if width and indent_width is None:
            indent_width = min(width, TAB_WIDTH)
        if "\t" in margin and indent_width != TAB_WIDTH:
            raise GrammarError(
                f"{where} is indented with a tab, but lines above use {indent_width} spaces"
            )
        if width and width % indent_width:
            raise GrammarError(
                f"{where} is indented by {width} spaces, which isn't a multiple of {indent_width}"
            )
        depth = width // indent_width if width else 0

        if depth == 0 and text.startswith("@import "):
            parse_file_into(root, os.path.join(base_dir, text.split()[1]), importing, done)
            continue

        if depth >= len(path):
            raise GrammarError(f"{where} is indented too far: {text!r}")

        parent = path[depth]
        if depth > 0 and parent.is_leaf:
            start_definition(parent)

        node = Node(text)
        node.source = where
        parent.add(node)
        path[depth + 1 :] = [node]
        if depth == 0:
            definitions.append(node)

    for node in definitions:
        if node.is_leaf:
            raise GrammarError(f"{node.source}: {node.key} has nothing indented under it")


def start_definition(node):
    """Turn a line into a definition or category, once there's something under it."""
    siblings = node.parent.children_by_key
    # Only here does = mark a passthrough: elsewhere it's part of a word
    if len(node.key) > 1 and node.key.endswith("="):
        del siblings[node.key]
        node.key = node.key[:-1]
        node.passthrough = True
        siblings[node.key] = node

    for other in node.parent:
        if other is not node and other.key == node.key and not other.is_leaf:
            raise GrammarError(f"{node.source}: {node.key} is already defined ({other.source})")


def tokenizeLeaf(node):
    """Turn a leaf holding a whole line into a sequence of token nodes."""
    tokens = node.key.split()
    node.type = "seq"
    node.key = "seq"
    node.optional = False
    for token in tokens:
        node.add(parse_token(token))


def parse_token(text):
    """Turn a token into a name, e.g. `$place`, or a word with its escapes removed."""
    node = Node(text)
    if node.type != "word":
        return node
    # Other backslashes are left alone: \\n is a line break
    return Node.word(re.sub(r"\\([%$@~?#\\])", r"\1", text))


def load_grammar(path):
    """Parse a grammar file and split its sequences, ready to generate from."""
    base_dir, filename = os.path.split(os.path.abspath(path))
    grammar = parse_file(base_dir, filename)
    grammar.map_leaves(tokenizeLeaf)
    return grammar
