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
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--run", help="Claim a scheduled invocation")
    group.add_argument("--owner", help="Handle a pending installation request")
    parser.set_defaults(func=_pulse)


def register(ctx):
    from .galere.staff import context, register_tool

    register_tool(ctx)
    ctx.register_hook("pre_llm_call", context)
    ctx.register_cli_command(
        name="galere-pulse", help="Internal Galère cron entry point", setup_fn=_parser, handler_fn=_pulse
    )
