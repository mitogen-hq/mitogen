import os
import weakref

import mitogen.core

import testlib


class Unreferenced(object):
    pass


class OnForkTest(testlib.TestCase):
    klass = mitogen.core.Side

    def setUp(self):
        super(OnForkTest, self).setUp()
        self._saved_fork_refs = self.klass._fork_refs
        self.klass._fork_refs = weakref.WeakValueDictionary()

    def tearDown(self):
        self.klass._fork_refs = self._saved_fork_refs
        super(OnForkTest, self).tearDown()

    def test_closes_sides(self):
        rfd, wfd = os.pipe()
        try:
            side = self.klass(mitogen.core.Stream(), os.fdopen(rfd, 'rb', 0))
            self.assertEqual(1, len(self.klass._fork_refs))
            self.klass._on_fork()
            self.assertTrue(side.closed)
            self.assertEqual(0, len(self.klass._fork_refs))
        finally:
            os.close(wfd)

    def test_dead_reference(self):
        # https://github.com/mitogen-hq/mitogen/issues/1552
        # A Side was collected, but the WeakValueDictionary removal callback
        # has not yet run, so the entry still counts towards len().
        obj = Unreferenced()
        self.klass._fork_refs.data[id(obj)] = weakref.ref(obj)
        del obj
        self.assertEqual(1, len(self.klass._fork_refs))
        self.klass._on_fork()
        self.assertEqual(0, len(self.klass._fork_refs))
