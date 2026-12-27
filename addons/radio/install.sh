#!/bin/bash
# Adds the page Radio with SSH, as it was before the display could do it. The files are part of the station now.
# How to use it is in station/radio-install.sh, and in README.md beside this file.
exec bash "$(dirname "$0")/../../station/radio-install.sh" "$@"
