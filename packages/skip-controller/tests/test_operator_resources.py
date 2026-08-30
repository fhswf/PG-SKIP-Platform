import ast
from pathlib import Path
import unittest


class OperatorResourceTests(unittest.TestCase):
    def test_all_handlers_use_the_declared_resource_constants(self):
        module_path = Path(__file__).parents[1] / "litellm_operator.py"
        tree = ast.parse(module_path.read_text())
        handler_names = {"create", "update", "delete", "timer"}

        decorators = []
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Attribute)
                    and decorator.func.attr in handler_names
                ):
                    decorators.append(decorator)

        self.assertEqual(len(decorators), 4)
        expected = ["GROUP", "VERSION", "RESOURCE_PLURAL"]
        for decorator in decorators:
            self.assertEqual(
                [argument.id for argument in decorator.args[:3]],
                expected,
            )


if __name__ == "__main__":
    unittest.main()
