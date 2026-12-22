# Limit the backups `desktop` keeps

**State:** the owner chose option 1 below on 2026-12-22. No version bump: the owner asks for the release.

## Problem

`claude-relay desktop` copies the whole card folder to `claude-code-sessions_backup_<date>_<time>` before each
move, also when `watch` starts it, and nothing deletes the old copies. One Mac had 24 of them, from 207 to
841 MB each and 12.3 GB in all, and its disk filled up.

A copy that fails midway, for example on a full disk, also leaves part of a folder under a valid backup name.

## Options

| Option | Space | Deletes |
| --- | --- | --- |
| 1. APFS clones, and keep the 5 newest **(chosen)** | Almost none per new copy on APFS; a plain copy elsewhere | All but the 5 newest |
| 2. Keep the 5 newest, plain copies | About 4.2 GB for a folder of 841 MB, and it grows with the folder | All but the 5 newest |
| 3. APFS clones only | Almost none per new copy, but the number has no limit and the old copies stay | Nothing |

Also left out:

- **Keep 3.** `watch` tries a failed move up to 3 times, and each try makes a backup, so the tries could
  delete the copy from before the first one. That is the copy an undo needs.
- **Hard links to the previous backup.** They work on every file system. But once a backup is put back as the
  card folder, a card written in place would change in the other backups too. A clone is copy-on-write.
- **Back up only the target account's folder.** It is the only one `desktop` writes to. But whoever follows
  the undo steps with such a folder would lose the other accounts' cards.

## Plan

1. `make_backup` copies with `shutil.copytree` and a `copy_function` that calls macOS's `clonefile(2)` through
   `ctypes`. When the call fails (a volume that is not APFS) or does not exist (Linux), it uses `shutil.copy2`,
   as today.
2. The copy is made under `<backup name>.<pid>.partial` and gets the backup's name once it is complete. When it
   fails, the partial folder is deleted, the error goes on as today, and no old backup is deleted.
3. After a complete backup, `prune_backups` deletes all but the newest `desktop_backups` ones (new setting, 5 by
   default, 0 keeps them all).
   - It takes only real folders beside the card folder whose whole name is one `make_backup` gives:
     `<card folder>_backup_<8 digits>_<6 digits>`, with `_2`, `_3`… for a second one in the same second. Not
     files, and not symbolic links.
   - The order comes from the name. The folder's modification time is no use: the copy takes the original's.
   - The backup just made always stays, even when the clock went back and its name sorts as older.
   - A backup that cannot be deleted is a warning, not a failed move.
4. `--dry-run` and `--no-backup` delete nothing.
5. README and CHANGELOG, with a note that the first move after the upgrade deletes the copies past the limit.

## Acceptance

`tests/test_desktop.py`: how many stay and which; names that only look alike stay; `_10` is newer than `_2`; a
backup dated in the future does not cost the new one; a copy that fails midway leaves no folder and deletes no
backup; a backup that cannot be deleted does not fail the move; the setting, with 0 and a refused negative.
On macOS only: a backup's file shares its disk blocks with the original.
