"""Hermes entry point. Registering the plugin has no scheduling side effects."""


def _pulse(args):
    from .galere.host import installation
    from .galere.runtime import pulse, supervise

    store, staff = installation()
    if staff:
        raise ValueError("The Galère scheduler belongs to the default Hermes profile")
    if args.owner:
        from .galere.owner import apply

        apply(store, args.owner)
    elif args.run:
        supervise(store, args.run)
    else:
        pulse(store)


def _parser(parser):
    parser.description = (
        "Internal scheduler command. A run can start agents and publish changes. "
        "For interactive setup use hermes webapp → Galère → Connect a project. "
        "Manage scheduling in Settings → Installation."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--run", help="Claim a scheduled invocation")
    group.add_argument("--owner", help="Handle a pending installation request")
    parser.set_defaults(func=_pulse)


def register(ctx):
    from .galere.keys import import_command, import_parser
    from .galere.staff import context, register_tool

    register_tool(ctx)
    ctx.register_hook("pre_llm_call", context)
    ctx.register_cli_command(
        name="galere-import-key",
        help="Save a GitHub App .pem for Galère in the default Hermes profile",
        setup_fn=import_parser,
        handler_fn=import_command,
    )
    ctx.register_cli_command(
        name="galere-pulse",
        help="Internal Galère scheduler. Manage jobs in the WebApp.",
        setup_fn=_parser,
        handler_fn=_pulse,
    )
