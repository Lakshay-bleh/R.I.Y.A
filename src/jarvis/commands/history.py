from jarvis.core.history_store import history

def show_history(args):
    for i,his in enumerate(history):
        print(i, his)

def add_history(his):
    history.append(his)