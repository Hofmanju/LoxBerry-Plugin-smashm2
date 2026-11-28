#!/bin/bash
# Steuerskript für den smashm2-Daemon: start | stop | restart | status | check
# Pfade setzt der LoxBerry-Installer ein (REPLACELB...-Platzhalter).
BIN="REPLACELBPBINDIR"
RUNTIME=/dev/shm/smashm2
PIDFILE="$RUNTIME/smashm2.pid"

run_as_loxberry() {
    if [ "$(id -u)" = "0" ]; then
        su loxberry -s /bin/bash -c "$1"
    else
        bash -c "$1"
    fi
}

is_running() {
    [ -f "$PIDFILE" ] || return 1
    local pid
    pid=$(cat "$PIDFILE" 2>/dev/null)
    [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && grep -q smashm2.py "/proc/$pid/cmdline" 2>/dev/null
}

start() {
    if is_running; then echo "smashm2 läuft bereits (PID $(cat "$PIDFILE"))"; return 0; fi
    run_as_loxberry "mkdir -p '$RUNTIME'; nohup '$BIN/smashm2_run.sh' > /dev/null 2>&1 &"
    for _ in 1 2 3 4 5 6; do is_running && break; sleep 0.5; done
    if is_running; then echo "smashm2 gestartet (PID $(cat "$PIDFILE"))"; else echo "smashm2 konnte nicht gestartet werden"; return 1; fi
}

stop() {
    if is_running; then
        local pid
        pid=$(cat "$PIDFILE")
        kill "$pid" 2>/dev/null
        for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
        kill -9 "$pid" 2>/dev/null
        echo "smashm2 gestoppt"
    fi
    pkill -f "$BIN/smashm2.py" 2>/dev/null
    return 0
}

case "$1" in
    start)   start ;;
    stop)    stop ;;
    restart) stop; sleep 1; start ;;
    status)  if is_running; then echo "running $(cat "$PIDFILE")"; else echo "stopped"; exit 1; fi ;;
    check)   is_running || start ;;
    *) echo "Aufruf: $0 {start|stop|restart|status|check}"; exit 2 ;;
esac
