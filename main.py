# IMPORTS 
import subprocess
import platform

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
    if user_system == "linux" | "darwin":
        subprocess.run(["clear"])
    elif user_system == "windows":
        # NEED TO STUDY ONCE
        subprocess.run('cls', shell=True) 

def exit_jarvis():
    print("Bye, user.")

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
while True:
    try:
        user_input = input("Enter a command ('help' to help or 'exit' to quit): ")
        user_input = user_input.lower()
        if commands[user_input]:
            commands[user_input]()
        else:
            wrong_command(user_input=user_input)

    except Exception as e:
        print(f"An error occurred: {e}")
