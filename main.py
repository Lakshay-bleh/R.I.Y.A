# IMPORTS 
import subprocess
import platform
import sys

#Command definitions

def hello_jarvis():
    print("Greetings, user")

def help_menu():
    help_text = '''
    Available commands
    hello       Greets the user
    help        Show this help menu
    exit        Close the assistant
    clear       Clear the terminal 
    '''
    print(help_text)

def clear_terminal():
    user_system = platform.system().lower() 
    if user_system in {"linux" , "darwin"}:
        subprocess.run(["clear"])
    elif user_system == "windows":
        # NEED TO STUDY ONCE
        subprocess.run('cls', shell=True) 

def exit_jarvis():
    bye_text = "Bye, user."
    sys.exit(bye_text)
    
def wrong_command(user_input):
    print(f"You entered: {user_input}. Try Again")


# All the Commands
commands = {
    "hello": hello_jarvis,
    "help" : help_menu,
    "clear": clear_terminal,
    "exit" : exit_jarvis
}

# Main Process in CLI
def main():
    while True:
        user_input = input("Enter a command ('help' to help or 'exit' to quit): ")
        user_input = user_input.lower()

        command = commands.get(user_input)

        if command:
            command()
        else:
            wrong_command(user_input)

if __name__ == "__main__":
     main()
