# Connect the station to OpenClaw

The computer that runs OpenClaw sends a few numbers to the station every minute. The station cannot reach OpenClaw or your nodes, it only receives.

You need [openclaw-meshtastic](https://github.com/fintlp/openclaw-meshtastic) or [openclaw-meshcore](https://github.com/fintlp/openclaw-meshcore), version 2026.12.9 or newer.

## By chat

You stand at the display with your phone and write to your agent, for example by WhatsApp. No terminal is needed.

1. Write to your agent:

   > Install the skill @fintlp/mesh-station-connect and check if you can connect my mesh station.

2. On the display: cog wheel, PIN, **Mesh setup**, **OpenClaw**. It shows a code that is valid once, for five minutes.

   ![The code on the display](images/bind.png)

3. Take a photo of that page and send it to your agent. If your agent cannot see pictures, type the code and the address. It pairs, sends the first numbers and tells you when it is done.

Your agent must be allowed to run commands on the computer of the gateway. If it asks for an approval, you answer it in the chat, when [approvals are set up for your channel](https://docs.openclaw.ai/tools/exec-approvals).

The [skill](../skills/mesh-station-connect/SKILL.md) tells the agent to act only for you in a direct chat, never for a group or a message from the mesh. That is a rule for the agent and not a lock: a chat that other people can write to should have no access to commands at all, with or without this skill.

## With a terminal

On the computer that runs OpenClaw, in the folder `skills/mesh-station-connect` of this repository:

```sh
python3 mesh-station.py check
python3 mesh-station.py connect K7QM-2XPA-9RTD 192.0.2.20
```

`check` changes nothing. `connect` takes the code and the address from the display. `show` prints what is sent, `status` tells whether it works. If you use a named plugin account, add `--account meshtastic=NAME`. If the `openclaw` command is not found, add `--openclaw` with its full path.

## How the numbers get out

`connect` creates one automation in OpenClaw, **Mesh Monitor Station: send numbers**. OpenClaw starts the sender every minute, without a model. You see it under Automations, and you can pause it there.

**On a Mac:** macOS lets a background program reach devices in your network only after a person has allowed it at the screen. The automation runs as a part of the OpenClaw gateway. A gateway that reaches your node over the network already has this permission. Otherwise the check says "No route to host". Then allow it once under System Settings, Privacy & Security, Local Network, often the entry `node`.

**Without the automation:** `python3 mesh-station.py bind ADDRESS CODE` and `python3 mesh-station.py service install` start a background service of its own (LaunchAgent on macOS, user service on Linux). On macOS, Python then needs the permission above. On Linux, `loginctl enable-linger` keeps the service running while you are logged out.

To stop: ask your agent to disconnect the station, or run `python3 mesh-station.py disconnect`. Then **UNBIND** on the display.

## What is sent

Per network: stations heard in 1 h and 24 h, noise floor, channel load, the bot's airtime, battery, link state, hourly and daily history, and your radio warnings. Names of strangers, node ids, positions, keys and messages are never sent. The only names are the labels on your own warning list.

It reads the gateway method `<plugin>.dashboard.snapshot` (read-only). Nothing goes on air and no model is called.

## History and warnings

Both are off by default in the plugins, and the station says so where they would appear. Ask your agent "Turn on the station history" and "Set up radio warnings". With version 2026.12.14 of the plugins, the station history gives the display one value per day for 30 days. The curves for the last 24 hours and the radio warnings need a later version.
