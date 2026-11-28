#!/bin/bash
# Startet den Daemon mit einer Logdatei nach LoxBerry-Vorgabe (loxberry_log.sh).
# Die Logsitzung wird in der LoxBerry-Logdatenbank registriert und erscheint in der
# Plugin-Verwaltung unter "Logdateien". Das Loglevel stellt der Benutzer dort ein.
[ -z "$LBHOMEDIR" ] && [ -r /etc/environment ] && set -a && . /etc/environment && set +a
LOGFILE=""
if [ -n "$LBHOMEDIR" ] && [ -r "$LBHOMEDIR/libs/bashlib/loxberry_log.sh" ]; then
    PACKAGE=smashm2
    NAME=daemon
    LOGDIR="REPLACELBPLOGDIR"
    ADDTIME=1
    . "$LBHOMEDIR/libs/bashlib/loxberry_log.sh"
    LOGSTART "smashm2 Daemon"
    LOGINF "Starte SMA Sunny Home Manager 2.0 Daemon"
    LOGFILE="$FILENAME"
fi
[ -z "$LOGFILE" ] && LOGFILE="REPLACELBPLOGDIR/daemon.log"
exec python3 -u "REPLACELBPBINDIR/smashm2.py" --log "$LOGFILE"
