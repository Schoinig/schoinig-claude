"""The guide's text: how to work with this configuration, limited to what applies."""

from dataclasses import dataclass

SKILL_NOTE = (
    "Note: Claude does not start the main workflow commands (such as "
    "/grill-with-docs or /implement) on its own; you type them. Without them it "
    "starts right away, without asking questions or making a plan, and the result "
    "is often worse. Some skills, such as tdd and code-review, are still used "
    "automatically."
)
ROUTES = """\
Small task, one session (e.g. add a CSV export):
    /grill-with-docs -> /implement
Larger feature, several sessions (e.g. login with roles):
    /grill-with-docs -> /to-spec -> /to-tickets -> per ticket: /clear, /implement
Large project, way still unclear (e.g. your own booking app):
    /wayfinder (settles decisions, builds nothing) -> /to-spec -> /to-tickets \
-> per ticket: /clear, /implement
Once per repository, before the first of these: /setup-matt-pocock-skills
Not sure which command fits: /ask-matt"""
# What each shared building block changes, shown in the plan when it is new.
BLOCK_DESCRIPTIONS = {
    "mattpocock-skills": "adds commands that take you from an idea to finished code, "
    "such as /grill-with-docs and /implement.",
    "git-guardrails": "Claude can no longer push or throw away work in Git. You run "
    "such commands yourself.",
    "lean": "turns off built-in tools, skills and automatic memory that these commands "
    "do not need. Claude then has more room for your work.",
    "statusline": "shows model, folder, Git state, context, limits and cost below the "
    "input.",
    "project-status": "shows open tickets when a session starts, for projects that "
    "keep them as local files.",
}
REVERSIBLE = (
    "Values you set yourself stay as they are, and you can undo each point on its own. "
    "After the installation a short guide explains how; /schoinig:guide shows it again."
)
NOTHING_ACTIVE = (
    "Nothing from this configuration is active. Run /schoinig:install first."
)
SMALL_CONTEXT = "Fewer built-in tools keep the context small."
SCHEDULE_TOOLS = (
    "ScheduleWakeup",
    "CronCreate",
    "CronDelete",
    "CronList",
    "RemoteTrigger",
)
STATUS_LINE_SCRIPT = "fragments/statusline/statusline.sh"


@dataclass
class Difference:
    """One thing that behaves differently, and how to get the old way back."""

    text: str
    why: str
    undo: str
    in_settings: bool = True

    def __str__(self) -> str:
        return f"- {self.text}\n  Why: {self.why}\n  Undo: {self.undo}"


def denied_tools(settings: dict) -> list:
    permissions = settings.get("permissions")
    deny = permissions.get("deny") if isinstance(permissions, dict) else None
    return deny if isinstance(deny, list) else []


def has_our_status_line(settings: dict) -> bool:
    status_line = settings.get("statusLine")
    command = status_line.get("command") if isinstance(status_line, dict) else None
    # the installer shell-quotes a path with a space
    return isinstance(command, str) and command.rstrip("'").endswith(STATUS_LINE_SCRIPT)


def git_difference(guard_ready: bool) -> Difference:
    if guard_ready:
        return Difference(
            "Claude cannot push or run destructive Git commands (reset --hard, "
            "clean -f, branch -D, checkout ., restore .). Run them yourself.",
            "Nothing leaves your machine or gets lost without you.",
            "disable git-guardrails in /plugin",
            in_settings=False,
        )
    return Difference(
        "Every git command of Claude is blocked, because git-guardrails needs "
        "jq and mattpocock-skills.",
        "Without its rules it cannot tell safe commands from dangerous ones.",
        "install what is missing or disable git-guardrails in /plugin",
        in_settings=False,
    )


def differences(
    settings: dict, plugins: set[str], guard_ready: bool
) -> list[Difference]:
    deny = denied_tools(settings)
    with_skills = "mattpocock-skills" in plugins
    found = []
    if "git-guardrails" in plugins:
        found.append(git_difference(guard_ready))
    if "EnterPlanMode" in deny:
        text = "Claude does not enter plan mode on its own."
        if "ExitPlanMode" in deny:
            text += (
                " If you switch to it with Shift+Tab, the plan comes without an "
                "approval dialog. To have it carried out, leave plan mode with "
                "Shift+Tab."
            )
        found.append(
            Difference(
                text,
                "Planning happens in /grill-with-docs."
                if with_skills
                else SMALL_CONTEXT,
                "remove EnterPlanMode and ExitPlanMode from permissions.deny",
            )
        )
    if "AskUserQuestion" in deny:
        found.append(
            Difference(
                "Claude asks in plain text instead of a selection dialog.",
                SMALL_CONTEXT,
                "remove AskUserQuestion from permissions.deny",
            )
        )
    if any(t in deny for t in ("CronCreate", "ScheduleWakeup", "RemoteTrigger")):
        tools = ", ".join(t for t in SCHEDULE_TOOLS if t in deny)
        found.append(
            Difference(
                "Claude cannot schedule recurring or later runs.",
                SMALL_CONTEXT,
                f"remove {tools} from permissions.deny",
            )
        )
    if settings.get("disableBundledSkills") is True:
        text = (
            "Built-in skills such as /simplify, /loop, /schedule and /code-review "
            "are gone."
        )
        if with_skills:
            text += " For reviews use /mattpocock-skills:code-review."
        found.append(
            Difference(
                text,
                "Only skills you installed on purpose are loaded.",
                "set disableBundledSkills to false",
            )
        )
    if settings.get("disableWorkflows") is True:
        found.append(
            Difference(
                "Built-in workflows are off.",
                "Only what you installed on purpose is loaded.",
                "set disableWorkflows to false",
            )
        )
    if settings.get("autoMemoryEnabled") is False:
        found.append(
            Difference(
                "Claude does not remember things between sessions by itself.",
                "Knowledge belongs where you can see it: CLAUDE.md, GLOSSARY.md, ADRs.",
                "set autoMemoryEnabled to true",
            )
        )
    return found


def render(
    settings: dict,
    plugins: set[str],
    guard_ready: bool | None = None,
    settings_path: str | None = None,
) -> str:
    """The guide for these user settings and active plugins (names only).

    `guard_ready` says whether git-guardrails finds jq and its script, which does
    not depend on mattpocock-skills being enabled; by default it follows `plugins`.
    """
    if guard_ready is None:
        guard_ready = "mattpocock-skills" in plugins
    sections = []
    if "mattpocock-skills" in plugins:
        sections.append(f"How to work with it\n\n{ROUTES}\n\n{SKILL_NOTE}")
    found = differences(settings, plugins, guard_ready)
    if found:
        section = "What is different, and why\n\n" + "\n".join(map(str, found))
        if settings_path and any(d.in_settings for d in found):
            section += f"\n\nSettings are in {settings_path}."
        sections.append(section)
    also = []
    if "project-status" in plugins:
        also.append(
            "- project-status shows open tickets when a session starts, if the project "
            "keeps them as local files. It does not show issues on GitHub or GitLab."
        )
    if has_our_status_line(settings):
        also.append("- The status line shows context, limits, cost and Git state.")
    if also:
        sections.append("Also active\n\n" + "\n".join(also))
    return "\n\n".join(sections) or NOTHING_ACTIVE
