node_types = {
    '%': 'phrase',
    '@': 'ref',
    '~': 'synonym',
    '$': 'value',
}

class Node:
    def __init__(self, key):
        self.type = 'word'
        self.passthrough = False
        self.optional = False
        self.position = None
        self.source = None  # Where it was defined, for error messages

        # A name is a type character and some text, or % alone for the start
        # phrase. Only names can be optional: in "you?" it's punctuation.
        name = key[:-1] if key.endswith('?') else key
        if name[:1] in node_types and (len(name) > 1 or name == '%'):
            self.type = node_types[name[0]]
            self.optional = name != key
        elif key == '':
            self.type = 'root?'
        self.key = key

        self.parent = None
        self.children = []
        self.children_by_key = {}

    @classmethod
    def word(cls, text):
        """A regular word, even if it looks like a name, e.g. "$5"."""
        node = cls('')
        node.type = 'word'
        node.key = text
        return node

    @classmethod
    def flat(cls):
        """An empty sentence, to add words to."""
        node = cls('>')
        node.type = 'flat'
        return node

    @property
    def name(self):
        """The key without the `?` that marks it as optional."""
        return self.key[:-1] if self.optional else self.key

    @property
    def printable_key(self):
        if self.type == 'word':
            return self.parent.key + '.' + self.key
        else:
            return self.key

    def __str__(self):
        return self.str(0)

    def __getitem__(self, key):
        """Look up a child by index, by key, or by a dotted path of keys."""
        if isinstance(key, list):
            return self.descend(key)
        if isinstance(key, str):
            if key in self.children_by_key:
                return self.children_by_key[key]
            if '.' in key:
                return self.descend(key.split('.'))
            return None
        return self.children[key]

    def __setitem__(self, key, value):
        self.add(Node(key).add(value))

    def __contains__(self, key):
        return key in self.children_by_key

    def __len__(self):
        return len(self.children)

    def __iter__(self):
        return iter(self.children)

    @property
    def value(self):
        return ' '.join(child.key for child in self.children)

    def split(self, split):
        return self.key.split(split)

    def descend(self, keys):
        child = self[keys[0]]
        if child is None or len(keys) == 1:
            return child
        else:
            return child.descend(keys[1:])

    @property
    def is_root(self):
        return self.parent is None

    @property
    def is_leaf(self):
        return len(self.children) == 0

    @property
    def is_leaf_word(self):
        return self.type == 'word' and self.is_leaf

    def str(self, indent=0):
        if self.is_leaf_word:
            s = ' '
        else:
            s = (' ' * indent * 4)
            s += '( '
        s += str(self.key)
        if self.position is not None:
            s += ' ' + str(self.position)
        ci = 0
        for child in self.children:
            if self.in_flat or not child.is_leaf_word:
                s += "\n"
            if self.in_flat:
                s += str(ci)
            ci += 1
            s += child.str(indent + 1)
        if not self.is_leaf_word: s += ' )'
        return s

    @property
    def in_flat(self):
        return self.type == 'flat'

    def to_json(self):
        children = []
        for child in self.children:
            if child.is_leaf_word:
                children += [child.key]
            else:
                children += [child.to_json()]
        return {
            'key': self.key,
            'position': self.position,
            'children': children
        }

    @property
    def raw_str(self):
        s = ""
        if self.is_leaf:
            return '' if self.in_flat else self.key
        elif self.type == 'seq':
            return ' '.join([c.key for c in self.children])
        for child in self.children:
            s += child.raw_str + " "
        return s.strip()

    def add(self, child, type=None):
        if not isinstance(child, Node):
            child = Node(child)
        if type is not None:
            child.type = type
        self.children.append(child)
        self.children_by_key[child.key] = child
        child.parent = self
        return self

    def merge(self, child, type=None):
        if not isinstance(child, Node):
            child = Node(child)
        for child_child in child.children:
            if type is not None:
                child_child.type = type
            self.children.append(child_child)
            self.children_by_key[child_child.key] = child_child
        return self

    @property
    def is_array(self):
        if len(self.children) == 0:
            return False
        for child in self.children:
            if not child.is_leaf:
                return False
        return True

    def map_leaves(self, f):
        for child in self.children:
            if child.is_leaf:
                f(child)
            else:
                child.map_leaves(f)

    def has_parent(self, type, parent_line=()):
        if self.parent is None:
            return False, None
        elif self.parent.type == type:
            parent_line = [self.parent.key, self.key, *parent_line]
            return True, parent_line
        else:
            parent_line = [self.key, *parent_line]
            return self.parent.has_parent(type, parent_line)

