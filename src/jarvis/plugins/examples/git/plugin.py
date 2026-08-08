from jarvis.plugins.api import Plugin, PluginContext, Command

from jarvis.plugins.examples.git.client import (
    init,
    clone,
    status,
    status_short,
    log,
    log_all,
    show,
    diff,
    diff_cached,
    remote,
    branch,
    branch_all,
    create_branch,
    delete_branch,
    checkout,
    switch,
    create_switch,
    add,
    add_all,
    restore,
    restore_staged,
    commit,
    commit_amend,
    fetch,
    pull,
    push,
    push_set_upstream,
    merge,
    rebase,
    rebase_abort,
    merge_abort,
    stash,
    stash_pop,
    stash_list,
    stash_drop,
    tag,
    create_tag,
    delete_tag,
    config_list,
    reset,
    reset_hard,
    clean_preview,
    reflog,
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

        commands = [
            Command(
                "git-init",
                "Initialize a Git repository.",
                "git-init",
                self.git_init,
            ),
            Command(
                "git-clone",
                "Clone a Git repository.",
                "git-clone <url> [destination]",
                self.git_clone,
            ),

            Command(
                "git-status",
                "Show Git status.",
                "git-status",
                self.git_status,
            ),
            Command(
                "git-status-short",
                "Show short Git status.",
                "git-status-short",
                self.git_status_short,
            ),
            Command(
                "git-log",
                "Show recent commits.",
                "git-log",
                self.git_log,
            ),
            Command(
                "git-log-all",
                "Show commit graph.",
                "git-log-all",
                self.git_log_all,
            ),
            Command(
                "git-show",
                "Show a commit.",
                "git-show",
                self.git_show,
            ),
            Command(
                "git-diff",
                "Show working tree changes.",
                "git-diff",
                self.git_diff,
            ),
            Command(
                "git-diff-cached",
                "Show staged changes.",
                "git-diff-cached",
                self.git_diff_cached,
            ),
            Command(
                "git-remote",
                "Show remote repositories.",
                "git-remote",
                self.git_remote,
            ),

            Command(
                "git-branch",
                "Show branches.",
                "git-branch",
                self.git_branch,
            ),
            Command(
                "git-branch-all",
                "Show all branches.",
                "git-branch-all",
                self.git_branch_all,
            ),
            Command(
                "git-branch-create",
                "Create a branch.",
                "git-branch-create <name>",
                self.git_branch_create,
            ),
            Command(
                "git-branch-delete",
                "Delete a branch.",
                "git-branch-delete <name>",
                self.git_branch_delete,
            ),
            Command(
                "git-checkout",
                "Checkout a branch.",
                "git-checkout <branch>",
                self.git_checkout,
            ),
            Command(
                "git-switch",
                "Switch branches.",
                "git-switch <branch>",
                self.git_switch,
            ),
            Command(
                "git-switch-create",
                "Create and switch to a branch.",
                "git-switch-create <branch>",
                self.git_switch_create,
            ),

            Command(
                "git-add",
                "Stage files.",
                "git-add <file> [file...]",
                self.git_add,
            ),
            Command(
                "git-add-all",
                "Stage all changes.",
                "git-add-all",
                self.git_add_all,
            ),
            Command(
                "git-restore",
                "Restore files.",
                "git-restore <file> [file...]",
                self.git_restore,
            ),
            Command(
                "git-restore-staged",
                "Unstage files.",
                "git-restore-staged <file> [file...]",
                self.git_restore_staged,
            ),

            Command(
                "git-commit",
                "Create a commit.",
                "git-commit <message>",
                self.git_commit,
            ),
            Command(
                "git-commit-amend",
                "Amend the latest commit.",
                "git-commit-amend [message]",
                self.git_commit_amend,
            ),

            Command(
                "git-fetch",
                "Fetch remote changes.",
                "git-fetch",
                self.git_fetch,
            ),
            Command(
                "git-pull",
                "Pull remote changes.",
                "git-pull",
                self.git_pull,
            ),
            Command(
                "git-push",
                "Push commits.",
                "git-push",
                self.git_push,
            ),
            Command(
                "git-push-upstream",
                "Push and set upstream.",
                "git-push-upstream <branch>",
                self.git_push_upstream,
            ),

            Command(
                "git-merge",
                "Merge a branch.",
                "git-merge <branch>",
                self.git_merge,
            ),
            Command(
                "git-merge-abort",
                "Abort a merge.",
                "git-merge-abort",
                self.git_merge_abort,
            ),
            Command(
                "git-rebase",
                "Rebase onto a branch.",
                "git-rebase <branch>",
                self.git_rebase,
            ),
            Command(
                "git-rebase-abort",
                "Abort a rebase.",
                "git-rebase-abort",
                self.git_rebase_abort,
            ),

            Command(
                "git-stash",
                "Stash changes.",
                "git-stash",
                self.git_stash,
            ),
            Command(
                "git-stash-pop",
                "Apply latest stash.",
                "git-stash-pop",
                self.git_stash_pop,
            ),
            Command(
                "git-stash-list",
                "List stashes.",
                "git-stash-list",
                self.git_stash_list,
            ),
            Command(
                "git-stash-drop",
                "Drop latest stash.",
                "git-stash-drop",
                self.git_stash_drop,
            ),

            Command(
                "git-tag",
                "List tags.",
                "git-tag",
                self.git_tag,
            ),
            Command(
                "git-tag-create",
                "Create a tag.",
                "git-tag-create <name>",
                self.git_tag_create,
            ),
            Command(
                "git-tag-delete",
                "Delete a tag.",
                "git-tag-delete <name>",
                self.git_tag_delete,
            ),

            Command(
                "git-config",
                "Show Git configuration.",
                "git-config",
                self.git_config,
            ),

            Command(
                "git-reset",
                "Reset files.",
                "git-reset <file> [file...]",
                self.git_reset,
            ),
            Command(
                "git-reset-hard",
                "Hard reset the repository.",
                "git-reset-hard",
                self.git_reset_hard,
            ),

            Command(
                "git-clean-preview",
                "Preview files Git clean would remove.",
                "git-clean-preview",
                self.git_clean_preview,
            ),

            Command(
                "git-reflog",
                "Show Git reflog.",
                "git-reflog",
                self.git_reflog,
            ),
        ]

        for command in commands:
            context.register_command(command)

    def shutdown(self):
        pass

    # ========================================================
    # Helpers
    # ========================================================

    @staticmethod
    def output(result):
        success, output = result

        if output:
            print(output)

    # ========================================================
    # Repository
    # ========================================================

    def git_init(self, args):
        self.output(init())

    def git_clone(self, args):

        if not args:
            print("Usage: git-clone <url> [destination]")
            return

        url = args[0]
        destination = args[1] if len(args) > 1 else None

        self.output(clone(url, destination))

    # ========================================================
    # Information
    # ========================================================

    def git_status(self, args):
        self.output(status())

    def git_status_short(self, args):
        self.output(status_short())

    def git_log(self, args):
        self.output(log())

    def git_log_all(self, args):
        self.output(log_all())

    def git_show(self, args):
        self.output(show())

    def git_diff(self, args):
        self.output(diff())

    def git_diff_cached(self, args):
        self.output(diff_cached())

    def git_remote(self, args):
        self.output(remote())

    # ========================================================
    # Branches
    # ========================================================

    def git_branch(self, args):
        self.output(branch())

    def git_branch_all(self, args):
        self.output(branch_all())

    def git_branch_create(self, args):

        if not args:
            print("Usage: git-branch-create <name>")
            return

        self.output(create_branch(args[0]))

    def git_branch_delete(self, args):

        if not args:
            print("Usage: git-branch-delete <name>")
            return

        self.output(delete_branch(args[0]))

    def git_checkout(self, args):

        if not args:
            print("Usage: git-checkout <branch>")
            return

        self.output(checkout(args[0]))

    def git_switch(self, args):

        if not args:
            print("Usage: git-switch <branch>")
            return

        self.output(switch(args[0]))

    def git_switch_create(self, args):

        if not args:
            print("Usage: git-switch-create <branch>")
            return

        self.output(create_switch(args[0]))

    # ========================================================
    # Staging
    # ========================================================

    def git_add(self, args):

        if not args:
            print("Usage: git-add <file> [file...]")
            return

        self.output(add(args))

    def git_add_all(self, args):
        self.output(add_all())

    def git_restore(self, args):

        if not args:
            print("Usage: git-restore <file> [file...]")
            return

        self.output(restore(args))

    def git_restore_staged(self, args):

        if not args:
            print("Usage: git-restore-staged <file> [file...]")
            return

        self.output(restore_staged(args))

    # ========================================================
    # Commits
    # ========================================================

    def git_commit(self, args):

        if not args:
            print("Usage: git-commit <message>")
            return

        self.output(commit(" ".join(args)))

    def git_commit_amend(self, args):

        message = " ".join(args) if args else None

        self.output(commit_amend(message))

    # ========================================================
    # Remote
    # ========================================================

    def git_fetch(self, args):
        self.output(fetch())

    def git_pull(self, args):
        self.output(pull())

    def git_push(self, args):
        self.output(push())

    def git_push_upstream(self, args):

        if not args:
            print("Usage: git-push-upstream <branch>")
            return

        self.output(push_set_upstream(args[0]))

    # ========================================================
    # Merge / Rebase
    # ========================================================

    def git_merge(self, args):

        if not args:
            print("Usage: git-merge <branch>")
            return

        self.output(merge(args[0]))

    def git_merge_abort(self, args):
        self.output(merge_abort())

    def git_rebase(self, args):

        if not args:
            print("Usage: git-rebase <branch>")
            return

        self.output(rebase(args[0]))

    def git_rebase_abort(self, args):
        self.output(rebase_abort())

    # ========================================================
    # Stash
    # ========================================================

    def git_stash(self, args):
        self.output(stash())

    def git_stash_pop(self, args):
        self.output(stash_pop())

    def git_stash_list(self, args):
        self.output(stash_list())

    def git_stash_drop(self, args):
        self.output(stash_drop())

    # ========================================================
    # Tags
    # ========================================================

    def git_tag(self, args):
        self.output(tag())

    def git_tag_create(self, args):

        if not args:
            print("Usage: git-tag-create <name>")
            return

        self.output(create_tag(args[0]))

    def git_tag_delete(self, args):

        if not args:
            print("Usage: git-tag-delete <name>")
            return

        self.output(delete_tag(args[0]))

    # ========================================================
    # Config
    # ========================================================

    def git_config(self, args):
        self.output(config_list())

    # ========================================================
    # Reset
    # ========================================================

    def git_reset(self, args):

        if not args:
            print("Usage: git-reset <file> [file...]")
            return

        self.output(reset(args))

    def git_reset_hard(self, args):
        self.output(reset_hard())

    # ========================================================
    # Clean
    # ========================================================

    def git_clean_preview(self, args):
        self.output(clean_preview())

    # ========================================================
    # Reflog
    # ========================================================

    def git_reflog(self, args):
        self.output(reflog())