#!/bin/sh
# For adapter.sh, inside the simulated computer: a container has these only to read. Of /proc/sys only the part of the network, which each container has for itself.
mount -o remount,rw /sys
mount --bind /proc/sys/net /proc/sys/net
mount -o remount,bind,rw /proc/sys/net
