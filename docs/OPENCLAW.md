# Connect the station to OpenClaw

The computer that runs OpenClaw sends a few numbers to the station every minute. The station cannot reach OpenClaw or your nodes, it only receives.

## Bind

1. On the display: cog wheel, PIN, **Mesh setup**, **OpenClaw**. It shows a code that is valid once, for five minutes.

   ![The code on the display](images/bind.png)

2. On the computer that runs OpenClaw, in the folder `gateway` of this repository, type the command from the display:

   ```sh
   python3 mesh-station.py bind 192.0.2.20 K7QM-2XPA-9RTD
   ```

3. Look at what would be sent. This sends nothing:

   ```sh
   python3 mesh-station.py show
   ```

4. Start sending in the background (LaunchAgent on macOS, user service on Linux):

   ```sh
   python3 mesh-station.py service install
   ```

On macOS, allow the access when the system asks whether Python may find devices on your local network. Without it the service cannot reach the station: `~/.config/mesh-station/push.log` then says "No route to host", and the switch is under System Settings, Privacy & Security, Local Network.

On Linux, `loginctl enable-linger` keeps the user service running while you are logged out. If you use a named plugin account, add `--account meshtastic=NAME`. If the `openclaw` command is not found, add `--openclaw` with its full path.

To stop: `python3 mesh-station.py service remove`, then **Unbind** on the display.

## What is sent

Per network: stations heard in 1 h and 24 h, noise floor, channel load, the bot's airtime, battery, link state, hourly and daily history, and your radio warnings. Names of strangers, node ids, positions, keys and messages are never sent. The only names are the labels on your own warning list.

It reads the gateway method `<plugin>.dashboard.snapshot` (read-only). Nothing goes on air and no model is called.

## History and warnings

Both are off by default in the plugins, and the station says so where they would appear. Ask your agent "Turn on the station history" and "Set up radio warnings". With version 2026.12.14 of the plugins, the station history gives the display one value per day for 30 days. The curves for the last 24 hours and the radio warnings need a later version.
