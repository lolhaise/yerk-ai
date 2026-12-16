### room-tmp-deny-2026-12-13 (a room with people's shell reaches its allowed hosts again, and sees nothing in /tmp but what its own command writes there)

- A room whose privacy is not owner, a room with people among them, lost its shell's network when its temp folder moved into
  its own folder (room-tmp-2026-12-13): such a room's tools are held to its working folders, and Claude Code, which then hides
  the rest of the home from the shell, binds back its own temp folder but not the network bridge's socket beside it, so a
  fetch of a host the room's allowlist allows answered `Proxy CONNECT aborted`. The room's temp folder is now re-opened to its
  shell read only, whether that shell runs inside the daemon's wall or not. An owner room is handed no such folder and is as
  it was.
- A room with people's shell no longer reads /tmp: every other session's shell output under the shared Claude Code temp
  folder (the owner rooms' among it), the daemon's own work folders, other units' private folders and the names of every
  socket there. A command still writes a file in /tmp and reads it back; the next command finds it gone. The wall takes /tmp
  only together with the room's own temp folder: built without one, it leaves /tmp as it was, so the shell's network bridge
  is never hidden.
- A folder at /tmp/claude, whoever made it, was read and written by such a shell, since Claude Code binds that path back
  inside a denied /tmp. The wall names what it denies of /tmp, and /tmp/claude by name, as credential denies, which Claude
  Code never binds back. An install whose state folder sits in /tmp keeps the room's own folders and has every other entry of
  /tmp denied.
- Two more places are shut to such a shell: the cgroup tree, whose names are the services that run now, and /var/backups.
  /var/lib (TeX's formats) and /var/cache (the fonts' cache) stay open.
