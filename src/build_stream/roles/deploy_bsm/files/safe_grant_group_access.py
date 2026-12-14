# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.

"""Grant a group access to a container-writable tree without following links.

Equivalent to ``chgrp -R GID`` plus ``chmod -R u=rwX,g=rwX,o=rX`` but every
entry is opened with O_NOFOLLOW and changed through its descriptor. Symbolic
links, hard-linked files and non-regular/non-directory entries are skipped and
reported, so a compromised container cannot redirect the root-run change onto
host files outside the tree.
"""

import argparse
import os
import stat
import sys

OPEN_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)


def _target_mode(st_mode):
    """Return the mode after u=rwX,g=rwX,o=rX, keeping special bits."""
    execute = stat.S_ISDIR(st_mode) or bool(st_mode & 0o111)
    return (st_mode & 0o7000) | 0o664 | (0o111 if execute else 0)


def _apply(fd, gid, expect_dir, label, skipped):
    """fstat then fchown/fchmod; returns True when something changed."""
    st = os.fstat(fd)
    if expect_dir:
        if not stat.S_ISDIR(st.st_mode):
            skipped.append(f"{label}: not a directory")
            return False
    elif not stat.S_ISREG(st.st_mode):
        skipped.append(f"{label}: not a regular file")
        return False
    elif st.st_nlink > 1:
        skipped.append(f"{label}: hard-linked file")
        return False
    changed = False
    if st.st_gid != gid:
        os.fchown(fd, -1, gid)
        changed = True
    new_mode = _target_mode(st.st_mode)
    if new_mode != stat.S_IMODE(st.st_mode):
        os.fchmod(fd, new_mode)
        changed = True
    return changed


def grant(root, gid):
    """Apply group access under root. Returns (changed, skipped)."""
    skipped = []
    changed = False
    try:
        top_fd = os.open(root, OPEN_FLAGS | os.O_DIRECTORY)
    except FileNotFoundError:
        return False, skipped
    except OSError as exc:
        raise SystemExit(f"Refusing {root}: {exc.strerror} (symlink or not a directory)")
    os.close(top_fd)
    first = True
    for dirpath, dirnames, filenames, dirfd in os.fwalk(root, follow_symlinks=False):
        if first:
            changed |= _apply(dirfd, gid, True, dirpath, skipped)
            first = False
        for name in list(dirnames) + list(filenames):
            label = os.path.join(dirpath, name)
            is_dir = name in dirnames
            flags = OPEN_FLAGS | (os.O_DIRECTORY if is_dir else 0)
            try:
                fd = os.open(name, flags, dir_fd=dirfd)
            except OSError:
                skipped.append(f"{label}: symlink or unreadable entry")
                if is_dir:
                    dirnames.remove(name)
                continue
            try:
                changed |= _apply(fd, gid, is_dir, label, skipped)
            finally:
                os.close(fd)
    return changed, skipped


def main():
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gid", type=int, required=True)
    parser.add_argument("roots", nargs="+")
    args = parser.parse_args()
    any_changed = False
    for root in args.roots:
        changed, skipped = grant(root, args.gid)
        any_changed |= changed
        for item in skipped:
            print(f"SKIPPED {item}", file=sys.stderr)
    print("CHANGED" if any_changed else "UNCHANGED")


if __name__ == "__main__":
    main()
