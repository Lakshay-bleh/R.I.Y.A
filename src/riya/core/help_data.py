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
        "description": "Say text out loud with offline text-to-speech.",
        "usage": "speak <text>",
        "example": "speak Hello World",
        "notes": "Uses pyttsx3 when installed, otherwise the OS voice (SAPI, say, espeak).",
    },

    "do": {
        "description": "Give RIYA a goal and let it work it out: plan, act, check, summarise.",
        "usage": "do [--autonomous] [--steps N] <goal>",
        "example": "do what is my battery and volume",
        "notes": "Dangerous steps ask first. --autonomous skips the questions but never allows wiping disks.",
    },

    "voice": {
        "description": "Hands-free mode: say the wake word, then what you need.",
        "usage": "voice [--wake WORD] [--ptt ctrl+alt+space] [--no-wake]",
        "example": "voice --wake riya",
        "notes": "Needs `pip install riya[voice]`.",
    },

    "connect": {
        "description": "Connect RIYA to MCP servers, REST APIs, Home Assistant, MQTT or serial devices.",
        "usage": "connect list | remove <name> | test <name> | <kind> add <name> <target>",
        "example": "connect mcp add files npx -y @modelcontextprotocol/server-filesystem /tmp",
    },

    "daemon": {
        "description": "Run RIYA in the background with a local-only API and a scheduler.",
        "usage": "daemon [run|status|stop]",
        "example": "daemon status",
    },

    "autostart": {
        "description": "Start the RIYA daemon automatically at login.",
        "usage": "autostart on|off|status",
        "example": "autostart on",
    },

    "schedule": {
        "description": "Run an agent goal on a schedule (needs the daemon).",
        "usage": "schedule list | add <name> (--every MIN | --cron \"m h d M w\") <goal> | remove <name>",
        "example": "schedule add tidy --every 60 clean up my downloads folder",
    },

    "brain": {
        "description": "Show which AI model RIYA is using, or store an API key.",
        "usage": "brain [key <provider>]",
        "example": "brain",
    },

    "setup": {
        "description": "Set up RIYA's local AI: find or install Ollama and pull models that fit this computer.",
        "usage": "setup local [--plan] [--yes] [--gguf] | setup voice [--yes] | setup languages [hi ta ...] [--yes]",
        "example": "setup local --plan",
        "notes": "Shows download sizes and asks first. No account or API key needed.",
    },

    "models": {
        "description": "Show the local AI models installed, and which ones this machine should have.",
        "usage": "models",
        "example": "models",
    },

    "index": {
        "description": "Index a folder of your files so you can ask questions about them (all local).",
        "usage": "index <folder> [--name NAME]",
        "example": "index ~/Documents/notes",
    },

    "ask": {
        "description": "Ask a question about your indexed files, answered by the local model.",
        "usage": "ask <question> [--name NAME]",
        "example": "ask what did I write about the budget?",
    },

    "skill": {
        "description": "Save a successful multi-step run as a reusable routine, and rerun it.",
        "usage": "skill list | save <name> | run <name> [key=value ...] | show <name> | delete <name>",
        "example": "skill save tidy-downloads",
    },

    "tools": {
        "description": "The tools Riya made for herself when no tool fitted a job.",
        "usage": "tools mine | show <name> | run <name> [key=value ...] | delete <name>",
        "example": "tools mine",
    },

    "secrets": {"description": "Manage keys in the vault (never shown).", "usage": "secrets list | set <name> | rotate <name> | remove <name>", "example": "secrets list"},
    "approvals": {"description": "Actions waiting for your yes, from the daemon, automations, MCP clients and other devices.", "usage": "approvals [list] | approve <id|all> | deny <id|all>", "example": "approvals"},
    "changes": {"description": "Everything connectors changed, with undo where the service allows it.", "usage": "changes [list] | undo <id>", "example": "changes"},
    "auto": {"description": "Automations: run a goal or tool chain on a schedule, file change, webhook, new item or site outage.", "usage": "auto add <name> --trigger <t> --goal <g> | list | run <name> | remove <name> | log", "example": "auto add tidy --trigger every:60 --goal clean my downloads"},
    "devices": {"description": "Pair RIYA devices and run goals or tools on each other; list phones.", "usage": "devices list | code | add <host> --port N --code C | scan | run <name> <goal> | tool <name> <tool> | phone", "example": "devices list"},
    "mcp": {"description": "Serve RIYA's tools to Claude Desktop/Code or any MCP client.", "usage": "mcp serve [--http [--port N]]", "example": "mcp serve"},
    "wake": {"description": "The always-on 'Riya' wake word: status, pause the microphone, sensitivity, test a recording.", "usage": "wake [status|pause|resume|sensitivity <0-1>|test <file.wav>]", "example": "wake pause"},
    "popup": {"description": "Open the RIYA popup (type a request), or set up its keyboard shortcut.", "usage": "popup [--voice] [--install-hotkey [--hotkey <Super>r]] [--remove-hotkey]", "example": "popup --install-hotkey"},
    "phone": {"description": "Use RIYA from your phone: shows a QR code to pair, serves the phone app on your Wi-Fi.", "usage": "phone [on|off|status|code|list|revoke <id>] [--anywhere] [--http]", "example": "phone"},
    "reach": {"description": "Connect your email, calendar and Home Assistant (passwords are typed here, hidden, and kept in the vault); see boards and devices on the network.", "usage": "reach status | mail add <address> | calendar add <url> | ha connect <url> | boards | lan", "example": "reach status"},
    "vault": {"description": "Your own logins, kept encrypted on this computer: import your browser passwords once, import Google Keep notes, list sites (passwords are never shown).", "usage": "vault import-passwords <csv> | import-keep [--token] | list | add <site> <username> | remove <site>", "example": "vault list"},
    "ui": {"description": "Open the local web UI (connections, approvals, changes, automations, devices, chat).", "usage": "ui [--no-open]", "example": "ui"},

    "audit": {
        "description": "Show the most recent actions the agent took.",
        "usage": "audit [count]",
        "example": "audit 10",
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

    "model": {
        "category": "AI",
        "description": "Manage local models and model storage.",
        "usage": "model <action> [arguments]",
        "arguments": (
            "list                       List available models\n"
            "search <query>             Search models by name\n"
            "info <name>                Show model details\n"
            "load <name>                Load a model\n"
            "use <name>                 Alias for load\n"
            "unload                     Unload the current model\n"
            "remove <name>              Delete a model\n"
            "store <path> [name]        Store a model file in model storage\n"
            "download <url> [name]      Download a model from a URL\n"
            "cache <path> <name>        Cache a model file by name"
        ),
        "example": (
            "model list\n"
            "model info qwen\n"
            "model load qwen\n"
            "model remove qwen"
        ),
    },
    "ai": {
        "category": "AI",
        "description": "Display AI model and resource status.",
        "usage": "ai",
        "example": "ai",
    },
    "memory": {
        "category": "Memory",
        "description": "Remember, recall and manage what RIYA knows.",
        "usage": "memory <action> [arguments] [options]",
        "arguments": (
            "add <text>              Remember something\n"
            "list                    List remembered things\n"
            "show <id>               Show one memory in full\n"
            "search <text>           Find memories containing text\n"
            "similar <text>          Find memories that read alike\n"
            "tag <id> <tag>          Add a tag to a memory\n"
            "untag <id> <tag>        Remove a tag from a memory\n"
            "tags                    List every tag in use\n"
            "forget <id>             Delete one memory\n"
            "cleanup                 Remove expired memories\n"
            "count                   How many memories are stored\n"
            "clear                   Delete every memory\n"
            "\n"
            "--type <type>           fact, user_preference, conversation,\n"
            "                        task, workspace, system\n"
            "--tag <tag>             Filter or apply a tag (repeatable)\n"
            "--importance <n>        0-10 when adding, minimum when listing\n"
            "--expires-in <seconds>  Forget automatically after a delay"
        ),
        "example": (
            "memory add RIYA is my AI operating system\n"
            "memory add I prefer dark mode --type user_preference\n"
            "memory add deploy on friday --importance 8 --tag work\n"
            "memory add build passing --expires-in 3600\n"
            "memory search riya\n"
            "memory similar operating system\n"
            "memory list --tag work --importance 5\n"
            "memory cleanup"
        ),
        "notes": (
            "Memories are stored in ~/.riya/memory and persist between\n"
            "sessions. search matches text exactly; similar compares\n"
            "wording, so it finds memories that share words with the\n"
            "query without containing it verbatim.\n"
            "Expired memories stop appearing immediately but are only\n"
            "removed from disk by cleanup."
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

    "tool": {
        "description": "RIYA's framework for defining, discovering, and executing tools.",
        "usage": "tool <topic>",
        "topics": {
            "overview": {
                "description": "Understand how the RIYA Tool Framework works.",
                "usage": "help tool overview",
            },
            "arguments": {
                "description": "Learn how tools receive positional and keyword arguments.",
                "usage": "help tool arguments",
            },
            "schemas": {
                "description": "Learn how tool input schemas describe expected arguments.",
                "usage": "help tool schemas",
            },
            "outputs": {
                "description": "Learn how ToolResult represents execution outcomes.",
                "usage": "help tool outputs",
            },
            "execution": {
                "description": "Learn how ToolExecutor runs tools safely.",
                "usage": "help tool execution",
            },
            "chaining": {
                "description": "Learn how tool results can flow into other tools.",
                "usage": "help tool chaining",
            },
            "pipelines": {
                "description": "Learn how multiple tool operations can form a pipeline.",
                "usage": "help tool pipelines",
            },
            "parallel": {
                "description": "Learn how independent tools can run concurrently.",
                "usage": "help tool parallel",
            },
            "middleware": {
                "description": "Learn how middleware surrounds tool execution.",
                "usage": "help tool middleware",
            },
            "lifecycle": {
                "description": "Learn about tool lifecycle stages and hooks.",
                "usage": "help tool lifecycle",
            },
            "dependency-injection": {
                "description": "Learn how dependencies are provided to tools.",
                "usage": "help tool dependency-injection",
            },
            "security": {
                "description": "Learn about safety checks and execution controls.",
                "usage": "help tool security",
            },
        },
    },
    "chat": {
        "description": "Start an interactive AI conversation.",
        "usage": "chat",
        "example": "chat",
    },
}