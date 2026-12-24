import os
import shutil
import stat
import sys

prefix = os.environ.get("PREFIX")
if not prefix:
    exit(1)
target_platform = os.environ.get("target_platform")
is_unix = not (
    target_platform.startswith("win")
    if target_platform
    else sys.platform.startswith("win")
)
bin_dir = os.path.join(prefix, "bin" if is_unix else "Scripts")
binary_name = "opencode" if is_unix else "opencode.exe"
os.makedirs(bin_dir, exist_ok=True)
source_patterns = [binary_name, f"./{binary_name}", os.path.join(".", binary_name)]
source_file = next((p for p in source_patterns if os.path.isfile(p)), None)
if not source_file:
    exit(1)
dest_name = "opencode2" if is_unix else "opencode2.exe"
dest_file = os.path.join(bin_dir, dest_name)
shutil.copy2(source_file, dest_file)
if is_unix:
    os.chmod(
        dest_file,
        os.stat(dest_file).st_mode
        | stat.S_IEXEC
        | stat.S_IXUSR
        | stat.S_IXGRP
        | stat.S_IXOTH,
    )
