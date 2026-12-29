import difflib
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
    path = []
    try:
        return walk(root, current, values or {}, start_w, rng, path)
    except RecursionError:
        # The part of the path between the last two visits to the same place
        last = path.pop()
        while path and last not in path:
            last = path.pop()
        loop = [*path[len(path) - 1 - path[::-1].index(last) :], last] if path else [last]
        raise GrammarError(
            f"Too much recursion: {' > '.join(loop)}. "
            f"{last} needs more sequences that don't lead back to it"
        ) from None


def walk(root, current, values, start_w, rng, path):
    path.append(current.key)
    seq = rng.choice(current)

    # Picking a value that has categories, e.g. $location with city and state
    if seq.type != "seq":
        result = walk(root, seq, values, start_w, rng, path)
        path.pop()
        return result

    flat = Node.flat()
    tree = Node(current.key)
    in_category, names = current.has_parent("value")
    if in_category:
        tree.type = "value"
        tree.key = ".".join(names)

    for child in seq:
        key = child.name

        if child.optional and rng.random() < 0.5:
            continue

        # Expandable token, e.g. %phrase or ~synonym
        if child.type != "word":
            if key in values:
                sub_flat, sub_tree = supplied_value(key, values[key])
                passthrough = False
            else:
                definition = root[key]
                if definition is None:
                    raise GrammarError(
                        f"{tree.key} uses {key}, which is not defined "
                        f"(for a plain word, write \\{key})"
                    )
                sub_flat, sub_tree = walk(root, definition, values, start_w, rng, path)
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
            flat.add(Node.word(key))
            if tree.type == "value":
                tree.add(Node.word(key))

    path.pop()
    return flat, tree


def used_names(grammar):
    """Every name that appears in a sequence, with repeats."""
    for node in grammar:
        if node.type == "seq":
            yield from (token.name for token in node if token.type != "word")
        else:
            yield from used_names(node)


def check_values(grammar, values, label=str):
    """Raise an error for values that could never be used.

    `label` turns a name into what the user would type, for the error message.
    """
    for name, value in values.items():
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise GrammarError(f"The value of {label(name)} must be text or a number")
        # Stops at the first use, as this runs for every sentence
        if name in used_names(grammar):
            continue

        names = sorted(set(used_names(grammar)))
        # $place when the grammar only uses $place.city, or the other way around
        related = [n for n in names if n.startswith(name + ".") or name.startswith(n + ".")]
        similar = related or difflib.get_close_matches(name, names)
        hint = f". Did you mean {' or '.join(map(label, similar))}?" if similar else ""
        raise GrammarError(f"No sequence in the grammar uses {label(name)}{hint}")


def supplied_value(key, text):
    flat = Node.flat()
    tree = Node(key)
    for word in str(text).split():
        flat.add(Node.word(word))
        if key.startswith("$"):
            tree.add(Node.word(word))
    return flat, tree


def generate(grammar, entry="%", values=None, rng=random):
    """Generate one `(sentence, tree)` pair from a loaded grammar or a file path."""
    if not isinstance(grammar, Node):
        grammar = load_grammar(grammar)
    start = grammar[entry]
    if start is None:
        raise GrammarError(f"{entry} is not defined")
    check_values(grammar, values or {})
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
