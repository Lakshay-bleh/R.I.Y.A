import subprocess
import platform

print('''
Available commands
hello       Greets the user
help        Show this help menu
exit        Close the assistant
clear       Clear the terminal 
''')
while True:
    try:
        user_input = input("Enter a command ('help' to help or 'exit' to quit): ")
        if user_input.lower() == "hello":
            print("Hello, user")

        elif user_input.lower() == "help":
            print('''
Available commands
hello       Greets the user
help        Show this help menu
exit        Close the assistant
clear       Clear the terminal''')
        elif user_input.lower() == "clear":
            user_system = platform.system().lower() 
            if user_system == "linux" or user_system == "darwin":
                subprocess.run(["clear"])
            elif user_system == "windows":
                # NEED TO STUDY ONCE
                subprocess.run('start cmd.exe /k "cls"', shell=True)  

        elif user_input.lower() == 'exit':
            print("Bye, user")
            break

        else:
            # Process the command here
            print(f"You entered: {user_input}")

    except Exception as e:
        print(f"An error occurred: {e}")
