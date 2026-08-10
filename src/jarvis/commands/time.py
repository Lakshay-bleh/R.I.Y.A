# src/jarvis/commands/time.py

from datetime import datetime


def show_time(args):
    current_time = datetime.now().strftime("%H:%M:%S")
    print("Current time:", current_time)