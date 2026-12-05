"""Guard the port's runtime dependency boundary without loading model weights."""
import ast
import pathlib
import unittest

PACKAGE = pathlib.Path(__file__).resolve().parents[1] / 'native_h3'
FORBIDDEN = {'comfy', 'comfy_api', 'comfy_extras', 'comfy_kitchen', 'nodes', 'folder_paths', 'node_helpers'}


class IndependenceTests(unittest.TestCase):
    def test_package_has_no_comfy_runtime_imports(self):
        for path in PACKAGE.rglob('*.py'):
            tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [name.name.split('.')[0] for name in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    names = [(node.module or '').split('.')[0]]
                else:
                    continue
                self.assertFalse(FORBIDDEN.intersection(names), f'{path}:{node.lineno}')


if __name__ == '__main__':
    unittest.main()
