"""A fake disk for policy tests: no I/O. v2 never expands ~ or wildcards, so only links matter."""


class FakePaths:
    def __init__(self, links=None):
        self.links = links or {}

    def home(self, word):
        raise AssertionError("v2 must not expand ~")

    def glob(self, pattern):
        raise AssertionError("v2 must not expand wildcards")

    def real(self, path):
        path = self.links.get(path, path)
        return path if path.startswith("/") else "/" + path  # commands run in /


NO_LINKS = FakePaths()
