from typing import Callable, List, Union
import logging
import os

try:
    # GNU readline (Linux), libedit (macOS) or pyreadline3 (Windows):
    # gives bash-like line editing and history to every input() call
    import readline
except ImportError:
    readline = None

HISTORY_FILE = ".nyapix_history"
HISTORY_MAX_LENGTH = 1000

class Command:
    def __init__(self):
        pass

    command_name: str
    command_description: str
    command_args_list: List[str]
    command_func: Callable
    # Arguments from this index on are never written to history (i.e. passwords)
    command_secret_args_from: Union[int, None] = None

class Console:
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.commands = {"Uncategorized": []}
        self._setup_line_editing()

    def print(self, message):
        self.logger.info(message)

    def error(self, message):
        self.logger.error(message)

    def add_command(self, command: Command, category: Union[str, None] = None):
        if category is None:
            category = "Uncategorized"
        if category not in self.commands.keys():
            self.logger.info(f"Adding command '{category}' to command list")
            self.commands[category] = []
        if command not in self.commands[category]:
            self.commands[category].append(command)
            self.logger.info(f"Registered command '{command.command_name}' under category '{category}'")
        else:
            self.logger.error("Command already exists")

    def create_command(self, name: str, description: str, command_args_list: List[str], func: Callable, category: Union[str, None] = None,
                       secret_args_from: Union[int, None] = None):
        command = Command()
        command.command_name = name
        command.command_description = description
        command.command_args_list = command_args_list
        command.command_func = func
        command.command_secret_args_from = secret_args_from
        self.add_command(command, category)

    def find_command(self, name: str) -> Union[Command, None]:
        for category in self.commands:
            for i in self.commands[category]:
                if i.command_name == name:
                    return i
        return None

    def command_names(self) -> List[str]:
        names = ["help", "history", "exit"]
        for category in self.commands:
            names += [i.command_name for i in self.commands[category]]
        return names

    def run_command(self, data: List[str]):
        if len(data) == 0:
            return

        if data[0] == "help":
            self.print_help()
            return
        if data[0] == "history":
            self.print_history()
            return
        if data[0] == "exit":
            return

        command = self.find_command(data[0])
        if command is None:
            self.logger.error(f"Command '{data[0]}' not recognized")
            return

        try:
            command.command_func(data[1:])
        except KeyboardInterrupt:
            # Ctrl+C cancels the running command, not the console (like bash)
            print("\nCommand cancelled")
        except Exception as e:
            self.logger.error(f"Error occurred while executing command '{command.command_name}': {e}")

    def print_help(self):
        print("Available commands:")
        for category in self.commands:
            if len(self.commands[category]) == 0:
                continue
            print(f"\n{category}:")
            for i in self.commands[category]:
                args_str = ""
                if len(i.command_args_list) > 0:
                    args_str = " ".join([f"<{arg}>" for arg in i.command_args_list])
                print(f"  {i.command_name} {args_str}: {i.command_description}" if args_str != "" else f"  {i.command_name}: {i.command_description}")

        print("\nConsole:")
        print("  help: Show this help")
        print("  history: Show previous commands")
        print("  exit: Exit the console")
        if readline is not None:
            print("\nEditing: Left/Right move the cursor, Up/Down browse history, Tab completes commands,")
            print("Home/End or Ctrl+A/Ctrl+E go to start/end of line, Ctrl+W/Ctrl+U/Ctrl+K delete word/before/after cursor,")
            print("Ctrl+R searches history, Ctrl+C cancels, Ctrl+D exits")

    # Line editing & history

    def _setup_line_editing(self):
        if readline is None:
            self.logger.warning("readline is not available: line editing and history are disabled")
            return

        # Only console commands are recorded, not answers to prompts (title, description...)
        if hasattr(readline, "set_auto_history"):
            readline.set_auto_history(False)
        readline.set_history_length(HISTORY_MAX_LENGTH)
        try:
            if os.path.isfile(HISTORY_FILE):
                readline.read_history_file(HISTORY_FILE)
        except OSError as e:
            self.logger.warning(f"Could not read history file: {e}")

        readline.set_completer(self._complete)
        readline.set_completer_delims(" \t\n")
        if readline.__doc__ is not None and "libedit" in readline.__doc__:
            readline.parse_and_bind("bind ^I rl_complete")
        else:
            readline.parse_and_bind("tab: complete")

    def _complete(self, text: str, state: int) -> Union[str, None]:
        # Complete only the command name (first word of the line)
        if readline.get_line_buffer()[:readline.get_begidx()].strip() != "":
            return None
        matches = [name + " " for name in self.command_names() if name.startswith(text)]
        return matches[state] if state < len(matches) else None

    def _add_to_history(self, cmd: List[str]):
        if readline is None or len(cmd) == 0:
            return

        command = self.find_command(cmd[0])
        if command is not None and command.command_secret_args_from is not None:
            cmd = cmd[:command.command_secret_args_from + 1]
        line = " ".join(cmd)

        # Like bash's ignoredups: do not record the same command twice in a row
        length = readline.get_current_history_length()
        if length > 0 and readline.get_history_item(length) == line:
            return
        readline.add_history(line)

    def _save_history(self):
        if readline is None:
            return
        try:
            readline.write_history_file(HISTORY_FILE)
        except OSError as e:
            self.logger.warning(f"Could not save history file: {e}")

    def print_history(self):
        if readline is None:
            self.logger.error("History is not available (readline missing)")
            return
        for i in range(1, readline.get_current_history_length() + 1):
            print(f"{i:5}  {readline.get_history_item(i)}")

    def run(self):
        has_exit = False

        print(">>> Welcome to the Nyapix API CLI!")
        print(">>> Type 'help' for more information")
        print(">>> Type 'exit' to exit the console\n")

        try:
            while not has_exit:
                try:
                    cmd = input("\n> ")
                except KeyboardInterrupt:
                    # Ctrl+C drops the current line, like bash
                    print("^C")
                    continue
                except EOFError:
                    # Ctrl+D exits, like bash
                    print("exit")
                    break

                cmd = [i for i in cmd.strip().split(" ") if i != ""]
                if len(cmd) == 0:
                    continue

                self._add_to_history(cmd)
                self.run_command(cmd)
                if cmd[0] == "exit":
                    has_exit = True
        finally:
            self._save_history()
