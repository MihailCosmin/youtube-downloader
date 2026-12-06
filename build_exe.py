"""Build the exe with cx_Freeze and copy the data files the app opens by relative path.

The app reads files such as "src/ytb/yt-dlp_options.json" relative to its working
directory, so they are copied next to the exe under "src/".
"""
from glob import glob
from os import makedirs
from os.path import dirname, join, realpath
from shutil import copy2, copytree
from subprocess import run
from sys import executable, exit

root = dirname(realpath(__file__))

if run([executable, "setup.py", "build"], cwd=root).returncode != 0:
    exit("Build failed")

builds = glob(join(root, "build", "exe.*"))
if not builds:
    exit("No build folder found")
target = join(root, "build", sorted(builds)[-1].split("\\")[-1].split("/")[-1], "src")

for folder in ("images", "themes", "3rd", "config"):
    copytree(join(root, "src", folder), join(target, folder), dirs_exist_ok=True)

for file in ("ytb/easylist.txt", "ytb/yt-dlp_options.json", "widgets/easylist_clean.txt"):
    makedirs(dirname(join(target, file)), exist_ok=True)
    copy2(join(root, "src", file), join(target, file))

print("Finished building:", dirname(target))
