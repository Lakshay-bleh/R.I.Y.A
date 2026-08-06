""" NOT IN USE ANYMORE"""
""" SUITABLE FOR LINUX ."""
""" SWITCHED TO CROSS PLATFROM """

"""RELATED FILES: 
core/terminal.py

"""

# import os
# import readline

# from jarvis.core.registry import commands
# from jarvis.core.aliases import aliases
# from jarvis.core.config import get_all_config
# from jarvis.core.environment import get_all_env
# from jarvis.core.variables import get_all_vars



# def command_completion(prefix):
#     return sorted(
#         [
#             *commands.keys(),
#             *aliases.keys(),
#         ]
#     )


# def config_completion(prefix):
#     return [
#         key
#         for key in get_all_config().keys()
#         if key.startswith(prefix)
#     ]


# def env_completion(prefix):
#     return [
#         key
#         for key in get_all_env().keys()
#         if key.startswith(prefix)
#     ]


# def var_completion(prefix):
#     return [
#         key
#         for key in get_all_vars().keys()
#         if key.startswith(prefix)
#     ]


# def help_completion(prefix):
#     return sorted(
#         [
#             cmd
#             for cmd in commands.keys()
#             if cmd.startswith(prefix)
#         ]
#     )


# def file_completion(prefix):
#     return [
#         f
#         for f in os.listdir(".")
#         if f.startswith(prefix)
#     ]


# def dir_completion(prefix):
#     return [
#         d + "/"
#         for d in os.listdir(".")
#         if os.path.isdir(d) and d.startswith(prefix)
#     ]


# def complete(text, state):

#     line = readline.get_line_buffer()
#     words = line.split()

#     matches = []

#     # First word → complete commands
#     if len(words) == 0 or (len(words) == 1 and not line.endswith(" ")):
#         matches = [
#             cmd
#             for cmd in command_completion(text)
#             if cmd.startswith(text)
#         ]

#     else:

#         command = words[0]

#         if command == "help":
#             matches = help_completion(text)

#         elif command == "config":
#             matches = config_completion(text)

#         elif command == "env":
#             matches = env_completion(text)

#         elif command == "var":
#             matches = var_completion(text)

#         elif command in {
#             "cd",
#             "mkdir",
#             "tree",
#         }:
#             matches = dir_completion(text)

#         elif command in {
#             "cat",
#             "read",
#             "write",
#             "append",
#             "rm",
#             "cp",
#             "mv",
#             "touch",
#             "find",
#         }:
#             matches = file_completion(text)

#     if state < len(matches):
#         return matches[state]

#     return None


# def initialize_autocomplete():
#     readline.set_completer(complete)

#     readline.parse_and_bind("tab: complete")

#     # Show completions after one Tab
#     readline.parse_and_bind("set show-all-if-ambiguous on")

#     # Don't ask "Display all 50 possibilities?"
#     readline.parse_and_bind("set completion-query-items 0")