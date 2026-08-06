from jarvis.core.environment import get_all_env

def environment_commands(args):
    env = get_all_env()

    if not env:
        print("No environment variables.")
        return

    print("\nEnvironment Variables\n")

    for key, value in env.items():
        print(f"{key:<20} = {value}")

    print()