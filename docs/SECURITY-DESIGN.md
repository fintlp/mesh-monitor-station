# Security design

| Part | Runs as | Can do |
| --- | --- | --- |
| `server.py serve` | `mesh-station` | serve the screen to this computer only (127.0.0.1) |
| `server.py receive` | `mesh-station`, over SSH | store one checked JSON file |
| `direct.py` | `mesh-station`, sandboxed by systemd | read a node, write numbers |
| `flash.py`, only with `--flash` | `mesh-flash`, sandboxed by systemd | read and write a node on the USB port |
| Chromium | `mesh-kiosk` | open the station's own page, everything else is blocked |
| `admin.py` | root, through one sudo rule | the settings, after it has checked the PIN itself |

- **PIN:** stored as a salted scrypt hash. Five wrong tries lock it for five minutes. The PIN protects against people who can touch the display. It does not protect against someone who takes the memory card.
- **Binding:** the code has 59 random bits, works once, for five minutes and three tries. Both sides prove that they know it, so neither can be replaced by another device in the network. After that, SSH accepts only the exchanged keys, and sshd allows that key exactly one command.
- **Open ports:** SSH, and port 8138 only while a code is on the display.
- **Updates:** only from the published releases of this repository, over HTTPS, never to an older version. The address is fixed in the program. The list of files with their checksums must be signed with the maintainer's release key, which is not on GitHub. The signature covers the version, so an old release cannot return under a new number. Somebody who takes over the repository can therefore not send an update to stations that are already running. The first installation trusts the copy you download.
- **Nodes on USB:** a node can be written only when somebody with root rights has put it on the list and allowed it, and then only with the PIN. Firmware comes only from the two official repositories, whose names are fixed in the program, and must match a checksum in the signed station update. A verified full backup comes first. See [FLASHING.md](FLASHING.md).
- **Libraries:** pinned by version and checksum. A station update does not change them, `install.sh` does.
- **Before the PIN:** the station's version, the help, the licences and the progress of a job on a node can be seen without the PIN. They hold nothing private.
- **Jobs:** updates, WiFi changes and restarts never run at the same time.
- **Text from the mesh** is never treated as HTML, and the page allows no inline script.

## Your own login

Log in with an SSH key. When that works, switch password login off:

```sh
echo "PasswordAuthentication no" | sudo tee /etc/ssh/sshd_config.d/00-keys-only.conf
sudo systemctl reload ssh
```

Keep the open session until a second login with the key has worked. Your user name and password are not on the settings screen on purpose.
