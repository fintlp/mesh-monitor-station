"""Stands in for esptool. The memory of the chip is a file; the file "mode" says what goes wrong."""
import sys
from pathlib import Path

folder, args = Path(sys.argv[1]), sys.argv[2:]
flash = folder / "flash.bin"
mode = (folder / "mode").read_text() if (folder / "mode").exists() else ""
with open(folder / "calls", "a") as calls:
    calls.write(" ".join(args) + "\n")
command = next(a for a in args if a in ("read-mac", "read-flash", "verify-flash", "write-flash"))
rest = args[args.index(command) + 1:]
while rest and rest[0].startswith("--"):
    rest = rest[2:]
if command == "read-mac":
    print("MAC:                aa:bb:cc:00:11:" + ("99" if "other-node" in mode else "22"))
elif command == "read-flash":
    if "read-fails" in mode:
        sys.exit("A fatal error occurred: read")
    Path(rest[2]).write_bytes(flash.read_bytes())
    print("Reading 50.0 %\rReading 100.0 %")
elif command == "verify-flash":
    memory = flash.read_bytes()
    for at, file in zip(rest[::2], rest[1::2], strict=True):
        data = Path(file).read_bytes()
        if memory[int(at, 0):int(at, 0) + len(data)] != data:
            sys.exit("A fatal error occurred: verify")
else:
    memory = bytearray(flash.read_bytes())
    for at, file in zip(rest[::2], rest[1::2], strict=True):
        data, start = Path(file).read_bytes(), int(at, 0)
        whole = len(data) == len(memory)
        if "restore-fails" in mode and whole:
            sys.exit("A fatal error occurred: write")
        if "write-fails" in mode and not whole:
            memory[start:start + 100] = b"\0" * 100
            flash.write_bytes(memory)
            sys.exit("A fatal error occurred: lost connection")
        memory[start:start + len(data)] = data
    flash.write_bytes(memory)
