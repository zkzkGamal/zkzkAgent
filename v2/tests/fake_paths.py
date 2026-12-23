"""A fake disk for policy tests: no I/O. v2 never expands ~ or wildcards, so only links and folders matter."""


class FakePaths:
    def __init__(self, links=None, folders=None):
        self.links = links or {}
        self.folders = folders or {}  # a folder -> every path below it

    def home(self, word):
        raise AssertionError("v2 must not expand ~")

    def glob(self, pattern):
        raise AssertionError("v2 must not expand wildcards")

    def real(self, path):
        path = self.links.get(path, path)
        return path if path.startswith("/") else "/" + path  # commands run in /

    def below(self, folder, most):
        found = tuple(self.folders.get(folder, ()))
        return found if len(found) <= most else None


NO_LINKS = FakePaths()
