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
        "description": "Display the current JARVIS version.",
        "usage": "version",
        "example": "version",
    },

    "history": {
        "description": "Show previously executed commands.",
        "usage": "history",
        "example": "history",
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
        "description": "View or modify JARVIS configuration settings.",
        "usage": "config [key] [value]",
        "example": (
            "config\n"
            "config prompt\n"
            "config prompt JARVIS\n"
            "config history_limit 500"
        ),
    },

    "env": {
        "description": "Display all environment variables.",
        "usage": "env",
        "example": "env",
    },

    "get": {
        "description": "Display the value of an environment variable.",
        "usage": "get <key>",
        "example": "get HOME",
    },

    "set": {
        "description": "Create or update an environment variable.",
        "usage": "set <key> <value>",
        "example": (
            "set PROJECT JARVIS\n"
            "set EDITOR nano"
        ),
    },

    "unset": {
        "description": "Remove an environment variable.",
        "usage": "unset <key>",
        "example": (
            "unset PROJECT\n"
            "unset EDITOR"
        ),
    },

    "var": {
        "description": "View or manage session variables.",
        "usage": "var [name] [value]",
        "example": (
            "var\n"
            "var project\n"
            "var project JARVIS\n"
            "var unset project\n"
            "var reset"
        ),
    },

    "exit": {
        "description": "Exit the JARVIS shell.",
        "usage": "exit",
        "example": "exit",
    },
}