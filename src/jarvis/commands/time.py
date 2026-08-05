from datetime import datetime 
def show_time(args):
    now = datetime.now()
    current_time = datetime.now().strftime("%H:%M:%S")
    print("Current time: ",current_time, " IST")
