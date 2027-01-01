# A computer like a new Raspberry Pi with Raspberry Pi OS Lite, as far as a container can be one: the same Debian, systemd, NetworkManager, and SSH there but off.
# The sandbox: on a Raspberry Pi, the browser makes its own. Some computers, such as those of GitHub, forbid that inside a container.
FROM debian:trixie
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates chromium-sandbox curl dbus iproute2 libpam-systemd network-manager openssh-server python3 sudo systemd systemd-sysv systemd-timesyncd udev \
 && rm -rf /var/lib/apt/lists/* /usr/sbin/policy-rc.d /etc/ssh/ssh_host_* \
 && systemctl disable ssh.service \
 && mkdir -p /boot/firmware \
 && echo "console=serial0,115200 console=tty1 root=PARTUUID=00000000-02 rootfstype=ext4 fsck.repair=yes rootwait" > /boot/firmware/cmdline.txt \
 && echo "arm_64bit=1" > /boot/firmware/config.txt
# There is no screen, so the display draws into the memory. All else of its service stays as it is.
COPY no-screen.conf /etc/systemd/system/mesh-station-kiosk.service.d/no-screen.conf
# systemd leaves this one out in a container, and the installer hands it rules for the touch display.
COPY udev.conf /etc/systemd/system/systemd-udevd.service.d/container.conf
# Docker shows systemd its own services only to read. And systemd shares its mounts with its services on a real computer but not in a container:
# without that, a service does not find what LoadCredential hands it.
CMD ["/bin/sh", "-c", "mount -o remount,rw /sys/fs/cgroup && mount --make-rshared / && exec /sbin/init"]
STOPSIGNAL SIGRTMIN+3
