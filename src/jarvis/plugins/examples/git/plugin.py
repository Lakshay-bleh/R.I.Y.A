from jarvis.plugins.api import Plugin, PluginContext, Command

from jarvis.plugins.examples.git.client import (
    status,
    log,
    branch,
    add,
    commit,
    push,
    pull,
    diff,
)


class GitPlugin(Plugin):

    @property
    def name(self) -> str:
        return "git"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return "Git version control commands for JARVIS."

    def setup(self, context: PluginContext):

        self.context = context

        context.register_command(
            Command(
                name="git-status",
                description="Show Git repository status.",
                usage="git-status",
                handler=self.git_status,
            )
        )

        context.register_command(
            Command(
                name="git-log",
                description="Show recent Git commits.",
                usage="git-log",
                handler=self.git_log,
            )
        )

        context.register_command(
            Command(
                name="git-branch",
                description="Show Git branches.",
                usage="git-branch",
                handler=self.git_branch,
            )
        )

        context.register_command(
            Command(
                name="git-add",
                description="Stage files for commit.",
                usage="git-add <file> [file...]",
                handler=self.git_add,
            )
        )

        context.register_command(
            Command(
                name="git-commit",
                description="Create a Git commit.",
                usage="git-commit <message>",
                handler=self.git_commit,
            )
        )

        context.register_command(
            Command(
                name="git-push",
                description="Push commits to the remote repository.",
                usage="git-push",
                handler=self.git_push,
            )
        )

        context.register_command(
            Command(
                name="git-pull",
                description="Pull changes from the remote repository.",
                usage="git-pull",
                handler=self.git_pull,
            )
        )

        context.register_command(
            Command(
                name="git-diff",
                description="Show Git changes.",
                usage="git-diff",
                handler=self.git_diff,
            )
        )

    def shutdown(self):
        pass

    # -----------------------------------------
    # status
    # -----------------------------------------

    def git_status(self, args):

        success, output = status()

        print(output)

    # -----------------------------------------
    # log
    # -----------------------------------------

    def git_log(self, args):

        success, output = log()

        print(output)

    # -----------------------------------------
    # branch
    # -----------------------------------------

    def git_branch(self, args):

        success, output = branch()

        print(output)

    # -----------------------------------------
    # add
    # -----------------------------------------

    def git_add(self, args):

        if not args:
            print("Usage: git-add <file> [file...]")
            return

        success, output = add(args)

        print(output)

    # -----------------------------------------
    # commit
    # -----------------------------------------

    def git_commit(self, args):

        if not args:
            print("Usage: git-commit <message>")
            return

        message = " ".join(args)

        success, output = commit(message)

        print(output)

    # -----------------------------------------
    # push
    # -----------------------------------------

    def git_push(self, args):

        success, output = push()

        print(output)

    # -----------------------------------------
    # pull
    # -----------------------------------------

    def git_pull(self, args):

        success, output = pull()

        print(output)

    # -----------------------------------------
    # diff
    # -----------------------------------------

    def git_diff(self, args):

        success, output = diff()

        print(output)