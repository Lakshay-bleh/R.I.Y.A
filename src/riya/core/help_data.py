help_data = {
    "hello": {
        "description": "Print a welcome message.",
        "usage": "hello",
        "example": "hello",
    },

    "help": {
        "description": "Show available commands or help for a specific command.",
        "usage": "help [command]",
        "example": "help pwd",
    },

    "clear": {
        "description": "Clear the terminal screen.",
        "usage": "clear",
        "example": "clear",
    },

    "version": {
        "description": "Display the installed RIYA version.",
        "usage": "version",
        "example": "version",
    },

    "history": {
        "description": "Display previously executed commands.",
        "usage": "history",
        "example": "history",
        "notes": "Command history persists between sessions.",
    },

    "time": {
        "description": "Display the current system time.",
        "usage": "time",
        "example": "time",
    },

    "date": {
        "description": "Display the current system date.",
        "usage": "date",
        "example": "date",
    },

    "speak": {
        "description": "Convert text to speech.",
        "usage": "speak <text>",
        "example": "speak Hello World",
    },

    "pwd": {
        "description": "Print the current working directory.",
        "usage": "pwd",
        "example": "pwd",
    },

    "cd": {
        "description": "Change the current working directory.",
        "usage": "cd <directory>",
        "example": "cd Documents",
    },

    "ls": {
        "description": "List files and folders in the current directory.",
        "usage": "ls [directory]",
        "example": "ls",
    },

    "mkdir": {
        "description": "Create a new directory.",
        "usage": "mkdir <directory>",
        "example": "mkdir Projects",
    },

    "touch": {
        "description": "Create an empty file.",
        "usage": "touch <file>",
        "example": "touch notes.txt",
    },

    "cat": {
        "description": "Display the contents of a file.",
        "usage": "cat <file>",
        "example": "cat notes.txt",
    },

    "rm": {
        "description": "Delete a file.",
        "usage": "rm <file>",
        "example": "rm notes.txt",
    },

    "rmdir": {
        "description": "Delete an empty directory.",
        "usage": "rmdir <directory>",
        "example": "rmdir temp",
    },

    "cp": {
        "description": "Copy a file or directory.",
        "usage": "cp <source> <destination>",
        "example": "cp file.txt backup.txt",
    },

    "mv": {
        "description": "Move or rename a file or directory.",
        "usage": "mv <source> <destination>",
        "example": "mv old.txt new.txt",
    },

    "find": {
        "description": "Search for files or directories.",
        "usage": "find <name>",
        "example": "find notes.txt",
    },

    "tree": {
        "description": "Display the directory structure as a tree.",
        "usage": "tree [directory]",
        "example": "tree",
    },

    "write": {
        "description": "Write text to a file, replacing existing contents.",
        "usage": "write <file> <text>",
        "example": "write notes.txt Hello",
    },

    "read": {
        "description": "Read and display a file.",
        "usage": "read <file>",
        "example": "read notes.txt",
    },

    "append": {
        "description": "Append text to the end of a file.",
        "usage": "append <file> <text>",
        "example": "append notes.txt World",
    },

    "config": {
        "category": "Configuration",
        "description": "View or modify RIYA configuration settings.",
        "usage": "config [key] [value]",
        "arguments": (
            "<no arguments>      Show all configuration settings\n"
            "<key>               Show one setting\n"
            "<key> <value>       Update a setting\n"
            "reset              Restore all settings\n"
            "reset <key>        Restore one setting"
        ),
        "example": (
            "config\n"
            "config prompt\n"
            "config prompt RIYA\n"
            "config history_limit 500\n"
            "config reset\n"
            "config reset prompt"
        ),
        "notes": (
            "Configuration is persistent.\n"
            "Stored in ~/.riya/config.json."
        ),
    },

    "env": {
        "category": "Environment",
        "description": "View or manage environment variables.",
        "usage": "env [key] [value]",
        "arguments": (
            "<no arguments>      Show all environment variables\n"
            "<key>               Show one variable\n"
            "<key> <value>       Create or update a variable\n"
            "unset <key>         Remove one variable\n"
            "reset               Restore default variables"
        ),
        "example": (
            "env\n"
            "env HOME\n"
            "env USER riya\n"
            "env PROJECT riya\n"
            "env unset PROJECT\n"
            "env reset"
        ),
        "notes": (
            "Environment variables are persistent.\n"
            "Stored in ~/.riya/environment.json.\n"
            "Use $NAME to reference a variable."
        ),
    },
    # "get": {
    #     "description": "Display the value of an environment variable.",
    #     "usage": "get <key>",
    #     "example": "get HOME",
    # },

    # "set": {
    #     "description": "Create or update an environment variable.",
    #     "usage": "set <key> <value>",
    #     "example": (
    #         "set PROJECT riya\n"
    #         "set EDITOR nano"
    #     ),
    # },

    # "unset": {
    #     "description": "Remove an environment variable.",
    #     "usage": "unset <key>",
    #     "example": (
    #         "unset PROJECT\n"
    #         "unset EDITOR"
    #     ),
    # },

    "var": {
        "category": "Environment",
        "description": "View or manage session variables.",
        "usage": "var [name] [value]",
        "arguments": (
            "<no arguments>      Show all session variables\n"
            "<name>              Show one variable\n"
            "<name> <value>      Create or update a variable\n"
            "unset <name>        Remove one variable\n"
            "reset               Clear all session variables"
        ),
        "example": (
            "var\n"
            "var project\n"
            "var project riya\n"
            "var unset project\n"
            "var reset"
        ),
        "notes": (
            "Session variables are temporary.\n"
            "They are cleared when riya exits.\n"
            "Use $NAME to reference a variable."
        ),
    },
    "workspace": {
        "category": "Workspace",
        "description": "Create and manage project workspaces.",
        "usage": "workspace <action> [arguments]",
        "arguments": (
            "create <name> <path>       Create a new workspace\n"
            "init <name> [path]         Turn an existing directory into one\n"
            "open <name>                Open a workspace\n"
            "close                      Close the open workspace\n"
            "current                    Show the open workspace\n"
            "list                       List all workspaces\n"
            "info <name>                Show details of a workspace\n"
            "delete <name> [--files]    Delete a workspace\n"
            "config [key] [value]       Workspace-local configuration\n"
            "env [key] [value]          Workspace-local environment\n"
            "env unset <key>            Remove a workspace variable\n"
            "env reset                  Clear workspace variables\n"
            "packages [action]          status, init, activate, deactivate"
        ),
        "example": (
            "workspace create api ~/projects/api\n"
            "workspace init existing-project\n"
            "workspace open api\n"
            "workspace config editor vim\n"
            "workspace env API_URL http://localhost\n"
            "workspace packages activate\n"
            "workspace close"
        ),
        "notes": (
            "A workspace is a project with its own configuration,\n"
            "environment variables and package environment.\n"
            "Workspace settings override global settings while it is open.\n"
            "Deleting a workspace keeps its files unless --files is given."
        ),
    },
    "note": {
        "category": "Notes",
        "description": "Save and manage short notes.",
        "usage": "note <action> [value]",
        "arguments": (
            "add <text>          Save a new note\n"
            "list                Show all notes\n"
            "show <number>       Show one note\n"
            "delete <number>     Delete one note\n"
            "clear               Delete every note"
        ),
        "example": (
            "note add buy milk\n"
            "note list\n"
            "note show 1\n"
            "note delete 1\n"
            "note clear"
        ),
        "notes": (
            "Notes are stored in ~/.riya and persist between sessions."
        ),
    },
    "operators": {
        "category": "Shell",
        "description": "Built-in shell operators.",
        "usage": (
            "command1 ; command2\n"
            "command1 && command2\n"
            "command1 || command2\n"
            "command1 | command2\n"
            "command > file\n"
            "command >> file\n"
            "command < file\n"
            "( command )\n"
            "command &"
        ),
        "example": (
            "pwd ; ls\n"
            "build && run\n"
            "build || clean\n"
            "cat file | grep txt\n"
            "echo Hello > out.txt\n"
            "echo Hello >> out.txt\n"
            "cat < input.txt\n"
            "(pwd ; ls)\n"
            "sleep 5 &"
        ),
        "notes": (
            "Pipe execution is currently under development.\n"
            "Other operators are supported."
        ),
    },
    "autocomplete": {
        "category": "Shell",
        "description": "Automatically complete commands and paths using the Tab key.",
        "usage": "Press Tab while typing",
        "example": (
            "he<Tab>\n"
            "cd Doc<Tab>"
        ),
        "notes": (
            "Supports command and filesystem completion."
        ),
    },
    "history-navigation": {
        "category": "Shell",
        "description": "Navigate command history using the keyboard.",
        "usage": "↑ / ↓",
        "example": (
            "Press ↑ to recall the previous command.\n"
            "Press ↓ to move forward in history."
        ),
        "notes": (
            "History is preserved between sessions."
        ),
    },
    "syntax": {
        "category": "Shell",
        "description": "Supported shell syntax.",
        "usage": (
            "command\n"
            "command arg1 arg2\n"
            "(command)\n"
            "command1 ; command2\n"
            "command1 && command2\n"
            "command1 || command2\n"
            "command1 | command2\n"
            "command > file\n"
            "command >> file\n"
            "command < file\n"
            "command &"
        ),
        "example": (
            "(pwd ; ls) && echo Done"
        ),
    },
    "pipe": {
        "category": "Shell",
        "description": "Send the output of one command to another.",
        "usage": "command1 | command2",
        "example": "cat file.txt | grep hello",
        "notes": (
            "Parsing is supported.\n"
            "Execution will be available in a future version."
        ),
    },
    "pkg-search": {
        "description": "Search packages in enabled repositories.",
        "usage": "pkg-search <query>",
        "example": "pkg-search calculator",
    },
    "exit": {
        "description": "Exit the riya shell.",
        "usage": "exit",
        "example": "exit",
    },
}