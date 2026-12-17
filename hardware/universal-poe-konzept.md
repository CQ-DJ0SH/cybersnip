# cybersnip universal: Batterie oder PoE

Stand: 17.12.2026. Schaltplan als Entwurf vorhanden (`universal/`, Rev. 2.0-Entwurf), noch kein Layout. Grundlage ist Rev. 1.0 (nur Batterie, noch nicht gefertigt).

## Idee

Eine Platine, zwei Bestückungen, gleiche Firmware:

| | Bestückung Batterie | Bestückung PoE |
|---|---|---|
| Versorgung | 2 × AA Lithium | PoE nach IEEE 802.3af, 2 × AA als Reserve |
| Empfang von Befehlen | nach dem nächsten Heartbeat (Class A) | dauerhaft (Class C), solange PoE anliegt |
| PoE für das nachfolgende Gerät | bleibt auf 4/5 und 7/8 bestehen | wird nicht durchgereicht |
| Übertrager im Signalweg | nein, überbrückt | ja, ausgelegt für 10/100/1000BASE-T |
| Einbaurichtung | beliebig | Switch an die obere Buchse J1 |

## Aufbau

```
 J1 (Switch) ── Übertrager ── K1/K2 ── J2 (Gerät)
                    │ Mittelanzapfungen
               2 Gleichrichter
                    │ 36 … 57 V
               PoE-Modul, isoliert
                    │ 3,3 V
 2 × AA ────── Umschaltung ── Wio-E5, Relais, LEDs
```

1. **Abgriff vor den Relais.** Die Versorgung kommt von der Switch-Seite und bleibt auch im getrennten Zustand erhalten.
2. **Übertrager.** Bei Gigabit führen alle vier Paare Daten. Die Gleichspannung lässt sich deshalb nur über die Mittelanzapfungen eines Übertragers abgreifen. Vorschlag: Würth 749022011 (1000BASE-T, PoE bis 600 mA je Mittelanzapfung, nur Pins 13 bis 24, diese Seite gehört an J1; 17,6 × 17,15 mm, 6,0 mm hoch).
3. **Zwei Brückengleichrichter** (z. B. MB6S), damit PoE auf den Datenpaaren (Alternative A) und auf 4/5, 7/8 (Alternative B) funktioniert.
4. **PoE-Modul.** Vorschlag: Silvertel Ag9903-LPB (3,3 V, 4,9 W, SMD, 14 × 21 × 8 mm, 1500 V Isolation, Eingang 36 bis 57 V). Am Ausgang mindestens 100 µF (C18 = 150 µF Polymer). Schutzdiode SMAJ58A, Ferrite und 4,7 nF/2 kV nach Empfehlung des Datenblatts.
5. **Umschaltung mit Vorrang für PoE.** Eine einfache Dioden-Verknüpfung reicht nicht: Frische L91 liefern bis etwa 3,6 V und würden trotz PoE (3,1 bis 3,5 V) entladen. Der Umschalter TI TPS2116 (1,6 bis 5,5 V, rund 1,4 µA Eigenverbrauch) wählt PoE, solange es über etwa 2,8 V liegt (2,6 bis 3,0 V), sonst die Batterie. Er sperrt Rückstrom. C5 überbrückt die Umschaltzeit; das muss gemessen werden.
6. **PoE-Erkennung.** PB5 am Wio-E5 meldet „PoE vorhanden“. Die Firmware wechselt danach zwischen Class C und Class A und meldet den Wechsel an den Server.

## Bestückung nur Batterie

Übertrager, Gleichrichter, PoE-Modul und Umschaltung entfallen. Acht 0-Ω-Brücken (R24 bis R31) verbinden die vier Paare, R17 verbindet die Batterie direkt. Im Schaltplan steht die Zuordnung je Bauteil im Feld „Variante“ (beide, PoE, Batterie). Brücken und PoE-Teile dürfen nie gemeinsam bestückt werden. Die Pads bleiben als kurze Stichleitungen im Signalweg. Für 1 Gbit/s ist das voraussichtlich unkritisch, für 2,5 und 10 Gbit/s muss es gemessen werden.

## Wio-E5: neu benutzte Pins

Der Footprint hat alle 28 Lötpads wie in Rev. 1.0. Neu benutzt sind Pin 7 (PB4, Batteriespannung über Teiler 1 MΩ/1 MΩ) und Pin 11 (PB5, PoE vorhanden).

## Grundlast

Das Gerät braucht nur rund 10 mA (Schätzung). Das Modul verlangt laut Datenblatt mindestens 200 mA, sonst kann der Switch PoE wegen zu geringer Last abschalten. Nötig ist ein Lastwiderstand: 2 × 30 Ω parallel (R22, R23, je 1 W) ergeben 220 mA und 0,73 W Wärme. Sie brauchen Abstand zu Batterien und Antenne. Ein getakteter Betrieb kann die Wärme später verringern, das ist noch zu prüfen.

## Verhalten bei einem Angriff

- Schaltet jemand PoE am Switch ab, übernimmt die Batterie. Das Gerät bleibt per LoRaWAN steuerbar und reagiert dann wieder nach Heartbeat.
- Die Relais sind bistabil. Der Schaltzustand bleibt auch ohne jede Versorgung erhalten.
- Das Gerät hat keinen Ethernet-Controller. Es ist über das Netzwerkkabel nicht ansprechbar.
- Die Stromversorgung hängt im PoE-Betrieb am überwachten Netz. Ohne eingelegte Batterie fällt mit dem Switch auch die Fernsteuerung aus.

## Einschränkungen

- Ein nachfolgendes Gerät, das selbst PoE braucht (Telefon, Kamera, Access Point), wird nicht versorgt. Dafür ist die Batterie-Bestückung vorgesehen.
- Netzgeschwindigkeit in der PoE-Bestückung höchstens 1 Gbit/s.
- PoE-Seite und Geräteseite müssen auf der Platine getrennt geführt werden (1500 V Isolation, laut Silvertel mindestens 3 mm Abstand, keine gemeinsame Massefläche). Die Pads der 0-Ω-Brücken R24 bis R31 (Bauform 1206) liegen enger als 3 mm; das ist beim Layout zu klären.

## Platzbedarf

Auf 65 × 65 mm ist die Vorderseite belegt. Der Übertrager ist mit 6,0 mm höher als die Relais (5,6 mm) und passt so nicht unter das Batteriepack. Zwei Wege:

- **Rückseite bestücken:** Größe bleibt voraussichtlich 65 × 65 mm, das Gerät wird etwa 8 mm dicker. Die Bestückung wird beidseitig und damit teurer.
- **Platine verlängern:** einseitige Bestückung, dafür größer.

Empfehlung: Rückseite, weil Platine und Befestigungslöcher für beide Ausführungen gleich bleiben. Ob alles passt, zeigt erst das Layout.

## Offene Punkte

1. Layout der universellen Platine
2. Umschaltung PoE/Batterie: Umschaltzeit und Rückspeisung
3. Grundlast und Verhalten an mehreren Switches
4. Signalqualität bei 1 Gbit/s mit Übertrager, Relais und Buchsen
5. Erwärmung neben den Batterien
6. Preise und Verfügbarkeit von Übertrager und PoE-Modul

## Quellen

- TI TPS2116, Datenblatt Rev. A: https://www.ti.com/lit/ds/symlink/tps2116.pdf
- Silvertel Ag9900, Datenblatt V3.5, März 2026: https://silvertel.com/images/datasheets/Ag9900M-datasheet-ultra-miniature-isolated-Power-over-Ethernet-POE-module.pdf
- Würth 749022011, Datenblatt Rev. 002.000: https://www.we-online.com/components/products/datasheet/749022011.pdf
- LoRaWAN-Geräteklassen, Semtech: https://www.semtech.com/uploads/technology/LoRa/lorawan-device-classes.pdf
