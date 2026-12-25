#!/bin/sh
# Disposable Webmin nodes only. No Docker socket or host reboot.
set -eu
test "$1 $2 $3" = '--host unix:///var/run/docker.sock container'
shift 3
id=$(printf '%064d' 1)
idle=$(printf '%064d' 2)
case $1 in
 ls) echo "$id"; echo "$idle";;
 inspect)
    state=running
    if test -f /tmp/stopped; then state=exited; fi
    echo "$id /lab $state timestamp false local none"
    echo "$idle /idle exited timestamp false local none";;
 stop)
    test ! -f /tmp/refuse-stop
    test "$*" = "stop --time 30 $id"
    cp /tmp/lab-boot /tmp/stopped
    echo "$id";;
 start)
    test "$*" = "start $id"
    test "$(cat /tmp/stopped)" != "$(cat /tmp/lab-boot)"
    mv /tmp/stopped /tmp/restored
    echo "$id";;
 *) exit 1;;
esac
