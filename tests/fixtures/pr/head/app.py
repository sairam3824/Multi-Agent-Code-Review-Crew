import subprocess


def add(a: int, b: int) -> int:
    return a + b


def run_user_code(command: str) -> str:
    return subprocess.check_output(command, shell=True, text=True)

