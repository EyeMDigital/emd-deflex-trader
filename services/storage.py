import os, json
from utils import DATA_PATH

class JsonStore:
    def __init__(self, path, default=None):
        # store JSON under DATA_PATH so it persists
        self.path = os.path.join(DATA_PATH, path)
        # Only fall back to {} when default is None:
        self.default = default if default is not None else {}
        self._ensure_file()


    def _ensure_file(self):
        if not os.path.exists(self.path):
            self.write(self.default)

    def read(self):
        with open(self.path, 'r') as f:
            return json.load(f)

    def write(self, data):
        with open(self.path, 'w') as f:
            json.dump(data, f, indent=2)
