import subprocess
import platform

def hello_jarvis():
    print("Greetings, user")

def help_menu():
    help = '''
    Available commands
    hello       Greets the user
    help        Show this help menu
    exit        Close the assistant
    clear       Clear the terminal 
    '''
    print(help)

def clear_terminal():
    user_system = platform.system().lower() 
    if user_system == "linux" or user_system == "darwin":
        subprocess.run(["clear"])
    elif user_system == "windows":
        # NEED TO STUDY ONCE
        subprocess.run('start cmd.exe /k "cls"', shell=True) 

def exit_jarvis():
    print("Bye, user.")

def wrong_command(user_input):
    print(f"You enetered: {user_input}. Try Again")


while True:
    try:
        user_input = input("Enter a command ('help' to help or 'exit' to quit): ")
        user_input = user_input.lower()
        if user_input == "hello":
            hello_jarvis()
        elif user_input == "help":
            help_menu()
        elif user_input == "clear":
             clear_terminal()
        elif user_input== 'exit':
            exit_jarvis()
            break
        else:
            wrong_command(user_input=user_input)

    except Exception as e:
        print(f"An error occurred: {e}")
