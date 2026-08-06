from pathlib import Path

#PATH LIB
# path.name        # JARVIS
# path.parent      # /home/lakshay/Desktop
# path.exists()    # True
# path.is_dir()    # True
# path.is_file()   # False

def get_curr_dir(args):
    current_directory = Path.cwd()
    print(current_directory)