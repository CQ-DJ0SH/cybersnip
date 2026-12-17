#!/bin/zsh
# Platine neu erzeugen: platzieren, Freerouting, fertigstellen, pruefen.  Aufruf: ./build_pcb.sh [--route]
set -e; cd "${0:a:h}"; export CS_TMP="${CS_TMP:-$(mktemp -d)}"
K=/Applications/KiCad/KiCad.app/Contents; PY=$K/Frameworks/Python.framework/Versions/Current/bin/python3; CLI=$K/MacOS/kicad-cli
JAR=~/Documents/KiCad/7.0/3rdparty/plugins/app_freerouting_kicad-plugin/jar/freerouting-1.9.0.jar   # 2.1.0 liess Verbindungen offen
$PY gen_pcb.py place 2>&1 | grep -E "platz|Platz|Error"
if [[ "$1" == "--route" || ! -f "$CS_TMP/cybersnip.ses" ]]; then rm -f $CS_TMP/cybersnip.ses; (cd $CS_TMP; /Library/Java/JavaVirtualMachines/temurin-17.jdk/Contents/Home/bin/java -jar $JAR -de cybersnip.dsn -do cybersnip.ses -mp 60 -mt 1 -da > fr.log 2>&1); fi
$PY gen_pcb.py finish 2>&1 | grep -E "SES|Vias|Error|error|Trace" || true
$CLI pcb drc --schematic-parity --severity-all -o drc.rpt cybersnip.kicad_pcb 2>&1 | grep -v Fontconfig
grep -E "^\[" drc.rpt | sort | uniq -c || true
