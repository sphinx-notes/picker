"""
sphinxnotes.picker.snippets
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Definitions of various snippets.

:copyright: Copyright 2024 Shengyu Zhang
:license: BSD, see LICENSE for details.
"""

from __future__ import annotations
from typing import TYPE_CHECKING
import itertools
from os import path
from pygments.lexers.shell import BashSessionLexer

from docutils import nodes

if TYPE_CHECKING:
    from sphinx.environment import BuildEnvironment


class MissingSourceError(ValueError):
    """A snippet cannot be traced to a source location."""


class Snippet(object):
    """
    Snippet is structured fragments extracted from a single Sphinx document
    (usually, also a single reStructuredText file).

    :param nodes: nodes of doctree that make up this snippet.

    .. warning::

       Snippet will be persisted to disk via pickle, to keep it simple,
       it CAN NOT holds reference to any doctree ``nodes``
       (or even any non-std module).
    """

    #: docname where the snippet is located, can be referenced by
    # :rst:role:`doc`.
    docname: str

    #: Absolute path to the source file.
    file: str

    #: Line number range of source file (:attr:`Snippet.file`),
    #: left closed and right opened.
    lineno: tuple[int, int]

    #: The source text read from source file (:attr:`Snippet.file`),
    # in Markdown or reStructuredText.
    source: list[str]

    #: Text representation of the snippet, usually generated form
    # :meth:`nodes.Element.astext`.
    text: list[str]

    #: The possible identifier key of snippet, which is picked from nodes'
    #: (or nodes' parent's) `ids attr`_.
    #:
    #: .. _ids attr: https://docutils.sourceforge.io/docs/ref/doctree.html#ids
    refid: str | None

    def __init__(self, *nodes: nodes.Element) -> None:
        assert len(nodes) != 0

        env: BuildEnvironment = nodes[0].document.settings.env  # type: ignore

        located = [n for n in nodes if n.line and n.source and path.isfile(n.source)]
        if not located:
            raise MissingSourceError('No source location for snippet')
        self.file = located[0].source
        docname = env.path2doc(self.file)
        # A MyST include can have a real source file (e.g. part.inc) but
        # no document of its own. Its anchor belongs to the containing page.
        if not docname and (source := nodes[0].document.get('source')):
            docname = env.path2doc(source)
        if not docname:
            raise MissingSourceError(f'No document for {self.file}')
        self.docname = docname

        local = [n for n in located if n.source == self.file]
        self.lineno = (
            min(_line_of_start(n) for n in local),
            max(_line_of_end(n) for n in local),
        )

        source = []
        with open(self.file, 'r') as f:
            start = self.lineno[0] - 1
            stop = self.lineno[1] - 1
            for line in itertools.islice(f, start, stop):
                source.append(line.strip('\n'))
        self.source = source

        text = []
        for node in nodes:
            text.extend(node.astext().split('\n'))
        self.text = text

        # Find exactly one ID attr in nodes
        self.refid = None
        for node in nodes:
            if node['ids']:
                self.refid = node['ids'][0]
                break

        # If no ID found, try parent
        if not self.refid:
            for node in nodes:
                if node.parent['ids']:
                    self.refid = node.parent['ids'][0]
                    break


class Code(Snippet):
    #: Language of code block
    lang: str
    #: Description of code block, usually the text of preceding paragraph
    desc: str

    def __init__(self, node: nodes.literal_block) -> None:
        assert isinstance(node, nodes.literal_block)

        self.lang = node['language']
        if self.lang not in BashSessionLexer.aliases:  # TODO: support more language
            raise ValueError(
                f'Language {self.lang} is not supported',
            )

        self.desc = ''
        # Use the preceding paragraph as descritpion. We usually write some
        # descritpions before a code block. For example, The ``::`` syntax is
        # a common way to create code block::
        #
        #   | Foo::       | <paragraph>
        #   |             |     Foo:
        #   |     Bar     | <literal_block xml:space="preserve">
        #   |             |     Bar
        #
        # In this case, the paragraph "Foo:" is the descritpion of the code block.
        # This convention also applies to the code, code-block, sourcecode directive.
        if isinstance(para := node.previous_sibling(), nodes.paragraph):
            # For better display, the trailing colon is removed.
            # TODO: https://en.wikipedia.org/wiki/Colon_(punctuation)#Computing
            self.desc += para.astext().replace('\n', ' ').rstrip(':：：︁︓﹕')
        if caption := node.get('caption'):
            # Use caption as descritpion.
            # All of code-block, sourcecode and code directives have caption option.
            # https://www.sphinx-doc.org/en/master/usage/restructuredtext/directives.html#directive-code-block
            self.desc += caption
        if not self.desc:
            raise ValueError(
                f'Node f{node} lacks description: a preceding paragraph or a caption'
            )

        if isinstance(para, nodes.paragraph):
            # If we have a paragraph preceding code block, include it.
            super().__init__(para, node)
            # Fixup text field, it should be pure code.
            self.text = node.astext().split('\n')
        else:
            super().__init__(node)


class WithTitle(object):
    title: str

    def __init__(self, node: nodes.Element) -> None:
        if not (title := node.next_node(nodes.title)):
            raise ValueError(f'Node f{node} lacks title')
        self.title = title.astext()


class Section(Snippet, WithTitle):
    def __init__(self, node: nodes.section) -> None:
        assert isinstance(node, nodes.section)
        Snippet.__init__(self, node)
        WithTitle.__init__(self, node)


class Document(Section):
    #: A set of absolute paths of dependent files for document.
    #: Obtained from :attr:`BuildEnvironment.dependencies`.
    deps: set[str]

    def __init__(self, node: nodes.document) -> None:
        assert isinstance(node, nodes.document)
        super().__init__(node.next_node(nodes.section))

        # Record document's dependent files
        self.deps = set()
        env: BuildEnvironment = node.settings.env
        for dep in env.dependencies[self.docname]:
            # Relative to documentation root -> Absolute path of file system.
            self.deps.add(path.join(env.srcdir, dep))


################
# Nodes helper #
################


def _line_of_start(node: nodes.Node) -> int:
    assert node.line
    if isinstance(node, (nodes.title, nodes.section)):
        section = node.parent if isinstance(node, nodes.title) else node
        if isinstance(section.parent, nodes.document):
            return 1
        # MyST reports the heading line. reStructuredText reports its underline.
        # Use the containing page's format even for files such as part.inc.
        suffix = path.splitext(node.document['source'])[1]
        if node.document.settings.env.config.source_suffix.get(suffix) != 'markdown':
            return max(1, node.line - 1)
        # Older MyST versions report one line too far into an include.
        # Only adjust when the preceding line actually contains this heading.
        if node.line > 1 and node.source != node.document['source']:
            with open(node.source) as f:
                prev = next(itertools.islice(f, node.line - 2, None), '').lstrip()
            title = section[0].rawsource or section[0].astext()
            if prev.startswith('#') and prev.lstrip('#').strip() == title:
                return node.line - 1
    return node.line


def _line_of_end(node: nodes.Node) -> int:
    next_node = node.next_node(descend=False, siblings=True, ascend=True)
    while next_node:
        # Line numbers from included files use a different coordinate system.
        if next_node.line and next_node.source == node.source:
            return _line_of_start(next_node)
        next_node = next_node.next_node(
            # Some nodes' line attr is always None, but their children has
            # valid line attr
            descend=True,
            # If node and its children have not valid line attr, try use line
            # of next node
            ascend=True,
            siblings=True,
        )
    # The end of the range is exclusive.
    if node.source and path.exists(node.source):
        with open(node.source) as f:
            return sum(1 for _ in f) + 1
    raise AttributeError('None source attr of node %s' % node)
