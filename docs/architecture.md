# Architecture and conventions

The flat package layout supports running modules directly from the checkout.
Project metadata targets the verified Python 3.14 series and newer.
Distribution packaging is deferred.

- Keep package initializers free of registration and execution side effects.
- Each agents/<id>/__main__.py owns its parser and per-run configuration.
  Add agent-specific arguments there. Share common options in core/cli.py.
- Use only the standard library, core and the agent's own modules.
  Core and package initializers outside individual agents must stay
  independent of agents. Use static imports so tests can check boundaries.
- Configure logging only during CLI execution. Each invocation defaults
  to WARNING and accepts --log-level. Use logging.getLogger(__name__)
  in library modules. Keep diagnostics on stderr and results on stdout.
  Never log secrets, account identifiers or raw datasets.
- Add synthetic unittest cases under tests/ for new behavior. Extend the
  expected agent list when adding a package. Never use real exports in tests.
