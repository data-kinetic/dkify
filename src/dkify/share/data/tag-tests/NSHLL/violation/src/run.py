import subprocess


def run(name: str) -> None:
    subprocess.run("echo " + name, shell=True, check=True)
