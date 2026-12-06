"""The layout engine's first two phases (the owner's approval, 2026-12-05; the research in the layout report's
ARCHITECTURE.md): the vocabulary (``vocabulary.py``: each general component's forms by width and height, the size each
needs and its skeleton, the boxes of its parts computed without drawing) and the critic (``critic.py``: findings in
sentences about a page, from the rules and models that are ready to vote; the others reported with weight zero).

The page's own copy of the vocabulary is ``web/ui/src/lib/vocabulary/`` (TypeScript, where a solver would run); the
two are held equal by ``tests/test_layout_vocabulary.py`` and both are held to the drawn page by
``tests/test_react_layout_skeleton.py`` (within 2 px)."""
