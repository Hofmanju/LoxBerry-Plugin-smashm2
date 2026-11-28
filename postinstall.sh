#!/bin/bash
# Läuft als Benutzer loxberry nach der Installation
chmod 755 REPLACELBPBINDIR/*.sh REPLACELBPBINDIR/*.py 2>/dev/null
mkdir -p "REPLACELBPDATADIR" "REPLACELBPLOGDIR"
if ! command -v python3 > /dev/null; then
    echo "<FAIL> python3 nicht gefunden"
    exit 2
fi
REPLACELBPBINDIR/smashm2_ctl.sh restart
echo "<OK> smashm2 installiert. Das Plugin sucht jetzt automatisch nach dem Sunny Home Manager."
exit 0
