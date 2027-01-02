"""Staff capabilities are fixed in code. The resource keys only identify help text."""

COMMON = (
    "help",
    "cards",
    "history",
    "forum.members",
    "forum.list",
    "forum.read",
    "forum.create",
    "forum.reply",
    "forum.close",
    "configuration",
)
COMMANDS = {
    "GitHubManager": ("intake", "dependencies", "retry", "priority", "feedback", "confirm", "close"),
    "ProjectManager": ("configure", "label"),
    "Technician": ("health", "dependencies", "terminate", "repair", "retry"),
    "RepairService": (
        "health",
        "documents",
        "configure",
        "repairs",
        "state.inspect",
        "state.propose",
        "state.apply",
        "prepare",
        "upstream.review",
        "upstream.publish",
        "propose",
        "assess",
        "retain",
    ),
}


def help_key(action, role=None):
    prefix = {
        None: "help",
        "GitHubManager": "github_help",
        "ProjectManager": "project_help",
        "Technician": "technician_help",
        "RepairService": "repair_help",
    }[role]
    return prefix + "_" + action.replace(".", "_")
