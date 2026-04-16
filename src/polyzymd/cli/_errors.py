"""Error handling utilities for the PolyzyMD CLI.

Provides a ``handle_cli_errors`` decorator that maps expected user-facing
exceptions (``pydantic.ValidationError``, ``FileNotFoundError``,
``ValueError``, ``NotImplementedError``) into :class:`click.ClickException`
instances with formatted messages.

This replaces the copy-pasted ``try / except Exception / sys.exit(1)``
blocks that used to appear in every top-level command in
``polyzymd.cli.main``.  Using :class:`click.ClickException` lets Click
format the error uniformly, set the exit code, and keep the exception
visible to test harnesses (``CliRunner.invoke(...).exception``).

Real bugs (``KeyError``, ``AttributeError``, ``RuntimeError`` from
unexpected places, etc.) are intentionally **not** caught here — they
propagate to Click's top-level handler, which surfaces a traceback so
the bug can be reported.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any, TypeVar

import click
from pydantic import ValidationError

F = TypeVar("F", bound=Callable[..., Any])


def _format_validation_error(exc: ValidationError) -> str:
    """Render a Pydantic ``ValidationError`` as a multi-line message.

    Each error is printed as ``loc → field: message`` on its own line,
    prefixed by a ``Configuration error:`` header.
    """
    lines = ["Configuration error:"]
    for error in exc.errors():
        loc = " → ".join(str(x) for x in error["loc"])
        lines.append(f"  {loc}: {error['msg']}")
    return "\n".join(lines)


def handle_cli_errors(func: F) -> F:
    """Decorator that converts expected exceptions to ``ClickException``.

    Mapping:

    - ``pydantic.ValidationError`` → ``ClickException`` with a multi-line
      ``loc → msg`` listing.
    - ``FileNotFoundError`` → ``ClickException("File not found: ...")``.
    - ``ValueError`` → ``ClickException("Validation error: ...")``.
    - ``NotImplementedError`` → ``ClickException("Not yet supported: ...")``.

    Other exceptions propagate unchanged so real bugs remain visible
    (Click's top-level handler will print them with a traceback when
    ``--verbose`` is set on the group).
    """

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return func(*args, **kwargs)
        except ValidationError as exc:
            raise click.ClickException(_format_validation_error(exc)) from exc
        except FileNotFoundError as exc:
            raise click.ClickException(f"File not found: {exc}") from exc
        except NotImplementedError as exc:
            raise click.ClickException(f"Not yet supported: {exc}") from exc
        except ValueError as exc:
            raise click.ClickException(f"Validation error: {exc}") from exc

    return wrapper  # type: ignore[return-value]
