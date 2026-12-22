#!/usr/bin/env python3
"""Mesh monitor station: reads a node directly, without OpenClaw.

Runs as mesh-station-direct.service and does nothing until a mesh is set to
network or USB in the settings. It only listens: it changes no setting on the node
and asks it to send nothing on air.

A node serves one connection at a time. So a node that OpenClaw or an app uses
must not be read from here; the settings refuse it, and this script stops when
the gateway starts to report the same mesh.
"""
import argparse
import asyncio
import collections
import contextlib
import json
import logging
import os
import statistics
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

USB = Path("/dev/serial/by-id")
LABELS = {"meshtastic": "Meshtastic", "meshcore": "MeshCore"}
HOUR = 3600
KEEP_DAYS = 90
READ_EVERY_S = 60
SHORT_S = 60  # a connection that ends this fast was probably taken by another program
WAITS_S = (30, 60, 120, 300, 600)


def iso(when):
    return datetime.fromtimestamp(when, timezone.utc).isoformat(timespec="seconds")


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


class Heard:
    """When each station was last heard. Ids stay in memory, only counts are written."""

    def __init__(self):
        self.last = {}

    def add(self, station, when):
        now = time.time()
        # Clocks on a mesh are often wrong, so a time ahead of ours does not count.
        if station and number(when) and now - 24 * HOUR < when <= now + 60:
            self.last[station] = max(when, self.last.get(station, 0))

    def count(self, seconds):
        limit = time.time() - seconds
        self.last = {k: v for k, v in self.last.items() if v > time.time() - 24 * HOUR}
        return sum(1 for v in self.last.values() if v > limit)


class Load:
    """Percent of the last hour, from counters of seconds that only grow."""

    def __init__(self):
        self.points = collections.deque()

    def add(self, seconds, now):
        if self.points and seconds < self.points[-1][1]:
            self.points.clear()  # the node restarted
        self.points.append((now, seconds))
        while self.points[0][0] < now - HOUR:
            self.points.popleft()

    def percent(self):
        if len(self.points) < 2 or self.points[-1][0] - self.points[0][0] < 5 * 60:
            return None
        (t0, s0), (t1, s1) = self.points[0], self.points[-1]
        return round(min(100, 100 * (s1 - s0) / (t1 - t0)), 1)


class History:
    """One line of numbers per hour."""

    def __init__(self, path):
        self.path = path
        self.rows = []
        with contextlib.suppress(OSError):
            for line in path.read_text().splitlines():
                with contextlib.suppress(ValueError):
                    row = json.loads(line)
                    if isinstance(row, list) and len(row) == 4 and number(row[0]):
                        self.rows.append(row)

    def add(self, now, noise, heard1h, heard24h):
        slot = int(now // HOUR) * HOUR
        if self.rows and self.rows[-1][0] >= slot:
            return
        self.rows.append([slot, noise, heard1h, heard24h])
        self.rows = [r for r in self.rows if r[0] > now - KEEP_DAYS * 24 * HOUR]
        write(self.path, "".join(json.dumps(r) + "\n" for r in self.rows))

    def view(self, now):
        days = {}
        for ts, noise, _, heard24h in self.rows:
            if ts > now - 30 * 24 * HOUR:
                days.setdefault(iso(ts)[:10], []).append((noise, heard24h))

        def middle(values):
            known = [v for v in values if v is not None]
            return round(statistics.median(known)) if known else None

        return {
            "hours": [[iso(ts), noise, heard1h] for ts, noise, heard1h, _ in self.rows if ts > now - 24 * HOUR],
            "days": [[day, middle(n for n, _ in rows), middle(h for _, h in rows)] for day, rows in days.items()],
        }


def write(path, text):
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".direct-")
    with os.fdopen(handle, "w") as out:
        out.write(text)
    os.replace(temp, path)


# ---- one reader per firmware ------------------------------------------------
# read(host, port, heard, publish, stopped) connects (without a port, host is a serial device), calls publish(values) about
# once a minute and returns or raises when the connection ends.

def read_meshtastic(host, port, heard, publish, stopped):
    from meshtastic.tcp_interface import TCPInterface

    class OneConnection(TCPInterface):
        def _reconnect(self):
            # The library would connect again every second and fight with another program.
            self._wantExit = True

    if port is None:
        from meshtastic.serial_interface import SerialInterface

        link = SerialInterface(host, timeout=60)
    else:
        link = OneConnection(host, portNumber=port, timeout=60)
    try:
        while not stopped():
            if link._wantExit or not link._rxThread.is_alive():
                raise ConnectionError("the node closed the connection")
            own = link.getMyNodeInfo() or {}
            for station, node in list(link.nodes.items()):
                if node.get("num") != own.get("num") and not node.get("viaMqtt"):
                    heard.add(station, node.get("lastHeard"))
            metrics, stats = own.get("deviceMetrics", {}), own.get("localStats", {})
            level = number(metrics.get("batteryLevel"))
            channel, sent = (number(stats.get(k, metrics.get(k))) for k in ("channelUtilization", "airUtilTx"))
            publish({
                "noiseDbm": number(stats.get("noiseFloor")) or None,  # 0 means unknown
                "channelPercent": None if channel is None else round(channel, 1),
                "ownPercent": None if sent is None else round(sent, 1),
                "battery": None if level is None else {"usb": True} if level > 100 else {"percent": level},
            })
            for _ in range(READ_EVERY_S):
                if stopped() or link._wantExit:
                    break
                time.sleep(1)
    finally:
        link.close()


def read_meshcore(host, port, heard, publish, stopped):
    asyncio.run(read_meshcore_async(host, port, heard, publish, stopped))


async def read_meshcore_async(host, port, heard, publish, stopped):
    from meshcore import EventType, MeshCore, SerialConnection

    if port is None:
        # Not create_serial: it tries other signal lines when nothing answers, and that restarts an ESP32.
        node = MeshCore(SerialConnection(host, 115200, cx_dly=0.1))
        if await asyncio.wait_for(node.connect(), 30) is None:
            await node.disconnect()
            raise ConnectionError("the node does not answer")
    else:
        node = await asyncio.wait_for(MeshCore.create_tcp(host, port), 30)
        if node is None:
            raise ConnectionError("the node does not answer")
    sent, busy, since = Load(), Load(), 0
    try:
        node.subscribe(EventType.ADVERTISEMENT, lambda event: heard.add(event.payload.get("public_key"), time.time()))
        while not stopped():
            radio = await node.commands.get_stats_radio()
            if not node.is_connected or radio.type != EventType.STATS_RADIO:
                raise ConnectionError("the node does not answer")
            power = await node.commands.get_bat()
            contacts = await node.commands.get_contacts(lastmod=since)
            if contacts.type == EventType.CONTACTS:
                for key, contact in contacts.payload.items():
                    heard.add(key, contact.get("last_advert"))
                    since = max(since, contact.get("lastmod") or 0)
            now = time.time()
            sent.add(radio.payload["tx_air_secs"], now)
            busy.add(radio.payload["tx_air_secs"] + radio.payload["rx_air_secs"], now)
            level = power.payload.get("level") if power.type == EventType.BATTERY else None
            publish({
                "noiseDbm": number(radio.payload["noise_floor"]) or None,
                "channelPercent": busy.percent(),
                "ownPercent": sent.percent(),
                "battery": {"volts": round(level / 1000, 2)} if level else None,
            })
            for _ in range(READ_EVERY_S):
                if stopped() or not node.is_connected:
                    break
                await asyncio.sleep(1)
    finally:
        await node.disconnect()


READERS = {"meshtastic": read_meshtastic, "meshcore": read_meshcore}


class Station:
    def __init__(self, folder, gateway_file):
        self.folder, self.gateway_file = folder, gateway_file
        self.networks = {}
        self.lock = threading.Lock()

    def save(self, mesh, network):
        with self.lock:
            self.networks[mesh] = {"id": mesh, "label": LABELS[mesh], "direct": True, "readAt": time.time(), **network}
            write(self.folder / "direct.json", json.dumps({"version": 1, "networks": list(self.networks.values())}))

    def used_by_gateway(self, mesh):
        try:
            if time.time() - self.gateway_file.stat().st_mtime > 24 * HOUR:
                return False
            return any(n.get("id") == mesh for n in json.loads(self.gateway_file.read_text())["networks"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return False

    def watch(self, mesh, host, port, read=None, sleep=time.sleep):
        read = read or READERS[mesh]
        heard, history = Heard(), History(self.folder / f"history-{mesh}.jsonl")
        failures = 0
        while True:
            if self.used_by_gateway(mesh):
                self.save(mesh, {"link": {"connected": False}, "error": "OpenClaw uses this mesh"})
                sleep(10 * 60)
                continue
            started = time.time()

            def publish(values, started=started):
                now = time.time()
                h1, h24 = heard.count(HOUR), heard.count(24 * HOUR)
                history.add(now, values["noiseDbm"], h1, h24)
                self.save(mesh, {"link": {"connected": True, "since": iso(started)}, "heard1h": h1, "heard24h": h24,
                                 "history": history.view(now), **values})

            try:
                read(host, port, heard, publish, lambda: self.used_by_gateway(mesh))
                continue
            except Exception as error:  # one node must not stop the other one
                print(f"{mesh}: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
            failures = failures + 1 if time.time() - started < SHORT_S * 2 else 1
            reason = "cannot reach the node"
            if failures >= 3 and port is None and mesh == "meshcore":
                reason = "no answer on USB, only the USB build of the MeshCore firmware can do that"
            elif failures >= 3:
                reason = "cannot reach the node, or another program uses it"
            self.save(mesh, {"link": {"connected": False}, "error": reason, "history": history.view(time.time())})
            sleep(WAITS_S[min(failures, len(WAITS_S)) - 1])


def main():
    top = argparse.ArgumentParser(description="Read nodes directly for the mesh monitor station.")
    top.add_argument("--folder", default="/var/lib/mesh-station")
    top.add_argument("--sources", default="/etc/mesh-station/sources.json")
    args = top.parse_args()
    logging.basicConfig(level=logging.CRITICAL)  # the libraries log names and keys
    try:
        sources = json.loads(Path(args.sources).read_text())
    except (OSError, ValueError):
        sources = {}
    folder = Path(args.folder)
    station = Station(folder, folder / "data.json")
    write(folder / "direct.json", json.dumps({"version": 1, "networks": []}))
    for mesh in READERS:
        source = sources.get(mesh) or {}
        where = {"direct": (source.get("host"), source.get("port")), "usb": (str(USB / source.get("device", "")), None)}.get(source.get("mode"))
        if where:
            threading.Thread(target=station.watch, args=(mesh, *where), daemon=True).start()
    while True:  # settings restart the service
        time.sleep(HOUR)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
