import argparse
import contextlib
import signal
import sys

import yaml
from jsonschema import ValidationError

from skip_template import (
    load_capability,
    load_template,
    render_capability,
    render_manifests,
    validate_capability,
    validate_template,
)


def _load_template(path: str):
    template = load_template(path)
    validate_template(template)
    return template


def _load_capability(path: str):
    capability = load_capability(path)
    validate_capability(capability)
    return capability


def _template_manifests(path: str):
    return render_manifests(_load_template(path))


def _capability_manifests(path: str):
    return [render_capability(_load_capability(path))]


def _error_message(exc: Exception) -> str:
    return exc.message if isinstance(exc, ValidationError) else str(exc)


def _cmd_validate(args: argparse.Namespace) -> int:
    failed = False
    for path in args.paths:
        try:
            loaded = args.loader(path)
        except (ValidationError, ValueError, FileNotFoundError) as exc:
            print(f"FAIL  {path}: {_error_message(exc)}", file=sys.stderr)
            failed = True
        else:
            print(f"OK    {path} ({loaded.name})")
    return 1 if failed else 0


def _cmd_render(args: argparse.Namespace) -> int:
    try:
        manifests = args.renderer(args.path)
    except (ValidationError, ValueError, FileNotFoundError) as exc:
        print(f"FAIL  {args.path}: {_error_message(exc)}", file=sys.stderr)
        return 1
    yaml.safe_dump_all(manifests, sys.stdout, sort_keys=False)
    return 0


def _add_commands(parser, kind: str, loader, renderer) -> None:
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    validate = subparsers.add_parser(
        "validate", help=f"Validate one or more {kind} directories"
    )
    validate.add_argument("paths", nargs="+", help=f"{kind} directories")
    validate.set_defaults(func=_cmd_validate, loader=loader)

    render = subparsers.add_parser(
        "render", help=f"Render {kind} cluster manifests to stdout"
    )
    render.add_argument("path", help=f"{kind} directory")
    render.set_defaults(func=_cmd_render, renderer=renderer)


def main(argv: list[str] | None = None) -> int:
    with contextlib.suppress(AttributeError, ValueError):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)

    parser = argparse.ArgumentParser(prog="skip", description="Skip platform CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    template = subparsers.add_parser("template", help="Work with app templates")
    _add_commands(template, "template", _load_template, _template_manifests)

    capability = subparsers.add_parser(
        "capability", help="Work with platform capabilities"
    )
    _add_commands(capability, "capability", _load_capability, _capability_manifests)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
