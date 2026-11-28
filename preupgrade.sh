#!/bin/bash
# Konfiguration vor dem Update sichern
# Aufruf durch LoxBerry: $1 Temp-Ordner, $2 Name, $3 Ordner, $4 Version, $5 LoxBerry-Basisordner
BK="/tmp/$1_upgrade"
mkdir -p "$BK"
REPLACELBPBINDIR/smashm2_ctl.sh stop > /dev/null 2>&1
cp -a "REPLACELBPCONFIGDIR/." "$BK/" 2>/dev/null
echo "<OK> Konfiguration gesichert"
exit 0
