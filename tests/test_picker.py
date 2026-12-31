from types import SimpleNamespace

import pytest
from docutils import nodes
from docutils.utils import new_document
from sphinx.project import Project

from sphinxnotes.picker.picker import pick


def add_section(parent, title, source, line):
    section = nodes.section(ids=[title.lower()])
    section += nodes.title(text=title)
    parent += section
    section.source = source
    section.line = line
    return section


@pytest.fixture
def guide(tmp_path):
    source = tmp_path / 'guide.md'
    source.write_text('# Guide\n\n## Before\n\nText\n\n## After\n\nLast line\n')
    tree = new_document(str(source))
    project = Project(tmp_path, ['.md'])
    env = SimpleNamespace(
        path2doc=project.path2doc,
        config=SimpleNamespace(source_suffix={'.md': 'markdown'}),
        metadata={},
        dependencies={'guide': set()},
    )
    tree.settings.env = env
    root = add_section(tree, 'Guide', str(source), 1)
    add_section(root, 'Before', str(source), 3)
    return SimpleNamespace(env=env), tree, root


@pytest.mark.parametrize('padding, line', [('', 1), ('\n', 2), ('\n', 3)])
def test_section_from_include(guide, tmp_path, padding, line):
    app, tree, root = guide
    # MyST sets the source to the included file, which has no Sphinx docname.
    part = tmp_path / 'part.inc'
    part.write_text(padding + '## Details\n\n- first\n- last\n')
    add_section(root, 'Details', str(part), line)
    add_section(root, 'After', root.source, 7)

    before, details, after, document = [s for s, _ in pick(app, tree, 'guide')]
    assert details.docname == 'guide'
    assert details.file == str(part)
    assert details.source == ['## Details', '', '- first', '- last']
    assert 'Text' in before.source
    assert 'Last line' in after.source
    assert document.title == 'Guide'


def test_adjacent_headings_in_include(guide, tmp_path):
    app, tree, root = guide
    part = tmp_path / 'part.inc'
    part.write_text('## A\nfirst\n## B\nsecond\n')
    add_section(root, 'A', str(part), 1)
    add_section(root, 'B', str(part), 3)

    _, a, b, _ = [s for s, _ in pick(app, tree, 'guide')]
    assert a.source == ['## A', 'first']
    assert b.source == ['## B', 'second']


def test_rst_section_keeps_title_above_underline(tmp_path):
    source = tmp_path / 'guide.rst'
    source.write_text('Guide\n=====\n\nDetails\n-------\n\nText\n')
    tree = new_document(str(source))
    env = SimpleNamespace(
        path2doc=Project(tmp_path, ['.rst']).path2doc,
        config=SimpleNamespace(source_suffix={'.rst': 'restructuredtext'}),
        metadata={},
        dependencies={'guide': set()},
    )
    tree.settings.env = env
    root = add_section(tree, 'Guide', str(source), 2)
    add_section(root, 'Details', str(source), 5)
    details, document = [s for s, _ in pick(SimpleNamespace(env=env), tree, 'guide')]
    assert details.source == ['Details', '-------', '', 'Text']
    assert document.source == source.read_text().splitlines()


def test_unlocatable_section_does_not_hide_other_snippets(guide):
    app, tree, root = guide
    add_section(root, 'Generated', None, None)
    add_section(root, 'After', root.source, 7)

    assert [s.title for s, _ in pick(app, tree, 'guide')] == [
        'Before',
        'After',
        'Guide',
    ]
