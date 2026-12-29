import random
import re

from nalgene.node import Node
from nalgene.parse import GrammarError, load_grammar


def walk_tree(root, current, values=None, start_w=0, rng=random):
    """Take a random walk down the grammar from `current`.

    Returns `(flat, tree)`: the words of the sentence, and the parse tree with
    each node's `position` as (first word, last word, number of words).

    `values` maps token names such as `$location` to the text to use for them.
    `rng` can be a `random.Random` for reproducible output.
    """
    values = values or {}
    seq = rng.choice(current)

    # Picking a value that has categories, e.g. $location with city and state
    if seq.type != "seq":
        return walk_tree(root, seq, values, start_w, rng)

    flat = Node(">")
    tree = Node(current.key)

    for child in seq:
        key = child.key

        # Optionally skip optional tokens (a lone "?" is just punctuation)
        if len(key) > 1 and key.endswith("?"):
            key = key[:-1]
            if rng.random() < 0.5:
                continue

        # Expandable token, e.g. %phrase or ~synonym
        if len(key) > 1 and key[0] in "%~$@":
            if key in values:
                sub_flat, sub_tree = supplied_value(key, values[key])
                passthrough = False
            else:
                definition = root[key]
                if definition is None:
                    raise GrammarError(f"{current.key} uses {key}, which is not defined")
                sub_flat, sub_tree = walk_tree(root, definition, values, start_w, rng)
                passthrough = definition.passthrough

            flat.merge(sub_flat)

            # Position in the sentence, by number of words
            n_words = len(sub_flat)
            sub_tree.position = (start_w, start_w + n_words - 1, n_words)
            start_w += n_words

            if key.startswith("~"):
                # Synonyms are left out of the tree, unless they're part of a value
                if tree.type == "value":
                    tree.merge(sub_flat)
            elif passthrough:
                tree.merge(sub_tree)
            else:
                tree.add(sub_tree)

        # Regular word
        else:
            start_w += 1
            flat.add(key)
            has_value_parent, parent_line = current.has_parent("value")
            if has_value_parent:
                tree.type = "value"
                tree.key = ".".join(parent_line)
                tree.add(key)
            elif current.type == "value":
                tree.add(key)

    return flat, tree


def supplied_value(key, text):
    flat = Node(">")
    tree = Node(key)
    for word in str(text).split():
        flat.add(word)
        if key.startswith("$"):
            tree.add(word)
    return flat, tree


def generate(grammar, entry="%", values=None, rng=random):
    """Generate one `(sentence, tree)` pair from a loaded grammar or a file path."""
    if not isinstance(grammar, Node):
        grammar = load_grammar(grammar)
    start = grammar[entry]
    if start is None:
        raise GrammarError(f"{entry} is not defined")
    flat, tree = walk_tree(grammar, start, values, rng=rng)
    return flat.raw_str, tree


# Tidying up sentences for display


def fix_sentence(sentence):
    return fix_capitalization(fix_punctuation(fix_newlines(fix_spacing(sentence))))


def fix_capitalization(sentence):
    parts = re.split(r"([.!?]\s+)", sentence)
    return "".join(part[:1].upper() + part[1:] for part in parts)


def fix_punctuation(sentence):
    fixed = re.sub(r"\s([,.!?])", r"\1", sentence).strip()
    if fixed and fixed[-1] not in ".!?":
        fixed += "."
    return fixed


def fix_newlines(sentence):
    return re.sub(r"\s*\\n\s*", "\n\n", sentence).strip()


def fix_spacing(sentence):
    return re.sub(r"\s+", " ", sentence)
