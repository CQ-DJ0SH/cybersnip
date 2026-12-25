# cybersnip universal: battery or PoE

As of 17 December 2026. A draft schematic exists (`universal/`, Rev. 2.0 draft), there is no layout yet. It is based on Rev. 1.0 (battery only, not manufactured yet).

## Idea

One board, two assembly variants, the same firmware:

| | Battery assembly | PoE assembly |
|---|---|---|
| Supply | 2 × AA lithium | PoE according to IEEE 802.3af, 2 × AA as backup |
| Receiving commands | after the next heartbeat (class A) | permanently (class C) while PoE is present |
| PoE for the downstream device | stays on 4/5 and 7/8 | is not passed through |
| Transformer in the signal path | no, bridged | yes, designed for 10/100/1000BASE-T |
| Orientation | any | switch on the top jack J1 |

## Structure

```
 J1 (switch) ── transformer ── K1/K2 ── J2 (device)
                    │ centre taps
               2 bridge rectifiers
                    │ 36 … 57 V
               PoE module, isolated
                    │ 3.3 V
 2 × AA ────── switch-over ── Wio-E5, relays, LEDs
```

1. **Tap before the relays.** The supply comes from the switch side and remains available in the disconnected state.
2. **Transformer.** With Gigabit, all four pairs carry data. The DC voltage can therefore only be taken from the centre taps of a transformer. Proposal: Würth 749022011 (1000BASE-T, PoE up to 600 mA per centre tap, pins 13 to 24 only, this side belongs to J1; 17.6 × 17.15 mm, 6.0 mm high).
3. **Two bridge rectifiers** (e.g. MB6S), so that PoE works on the data pairs (Alternative A) and on 4/5, 7/8 (Alternative B).
4. **PoE module.** Proposal: Silvertel Ag9903-LPB (3.3 V, 4.9 W, SMD, 14 × 21 × 8 mm, 1500 V isolation, input 36 to 57 V). At least 100 µF at the output (C18 = 150 µF polymer). Protection diode SMAJ58A, ferrites and 4.7 nF/2 kV as recommended in the datasheet.
5. **Switch-over with priority for PoE.** A simple diode OR is not enough: fresh L91 cells deliver up to about 3.6 V and would be discharged despite PoE (3.1 to 3.5 V). The power mux TI TPS2116 (1.6 to 5.5 V, about 1.4 µA quiescent current) selects PoE while it is above about 2.8 V (2.6 to 3.0 V), otherwise the battery. It blocks reverse current. C5 bridges the switch-over time; this has to be measured.
6. **PoE detection.** PB5 on the Wio-E5 reports "PoE present". The firmware then switches between class C and class A and reports the change to the server.

## Battery-only assembly

Transformer, rectifiers, PoE module and switch-over are omitted. Eight 0 Ω links (R24 to R31) connect the four pairs, R17 connects the battery directly. In the schematic, the field "Variant" of each component states where it belongs (both, PoE, battery). Links and PoE parts must never be fitted together. The pads remain as short stubs in the signal path. This is probably uncritical for 1 Gbit/s; for 2.5 and 10 Gbit/s it has to be measured.

## Wio-E5: newly used pins

The footprint has all 28 solder pads as in Rev. 1.0. Newly used are pin 7 (PB4, battery voltage via a 1 MΩ/1 MΩ divider) and pin 11 (PB5, PoE present).

## Base load

The device needs only about 10 mA (estimate). According to the datasheet the module requires at least 200 mA, otherwise the switch may turn PoE off because the load is too low. A load resistor is needed: 2 × 30 Ω in parallel (R22, R23, 1 W each) give 220 mA and 0.73 W of heat. They need distance from the batteries and the antenna. Pulsed operation may reduce the heat later; this still has to be checked.

## Behaviour during an attack

- If someone turns PoE off at the switch, the battery takes over. The device remains controllable via LoRaWAN and then responds after a heartbeat again.
- The relays are latching. The switching state is kept even without any supply.
- The device has no Ethernet controller. It cannot be addressed over the network cable.
- In PoE operation the power supply depends on the monitored network. Without batteries inserted, remote control fails together with the switch.

## Limitations

- A downstream device that needs PoE itself (phone, camera, access point) is not supplied. The battery assembly is intended for that.
- Network speed in the PoE assembly is 1 Gbit/s at most.
- The PoE side and the device side must be routed separately on the board (1500 V isolation, at least 3 mm distance according to Silvertel, no common ground plane). The pads of the 0 Ω links R24 to R31 (package 1206) are closer than 3 mm; this has to be resolved in the layout.

## Space

On 65 × 65 mm the front side is full. At 6.0 mm the transformer is higher than the relays (5.6 mm) and so does not fit under the battery pack. Two options:

- **Populate the back side:** the size probably stays 65 × 65 mm, the device becomes about 8 mm thicker. Assembly becomes double-sided and therefore more expensive.
- **Lengthen the board:** single-sided assembly, but larger.

Recommendation: back side, because the board and the mounting holes stay the same for both variants. Whether everything fits will only be shown by the layout.

## Open points

1. Layout of the universal board
2. PoE/battery switch-over: switch-over time and back-feeding
3. Base load and behaviour with several switches
4. Signal quality at 1 Gbit/s with transformer, relays and jacks
5. Heating next to the batteries
6. Prices and availability of the transformer and the PoE module

## Sources

- TI TPS2116, datasheet Rev. A: https://www.ti.com/lit/ds/symlink/tps2116.pdf
- Silvertel Ag9900, datasheet V3.5, March 2026: https://silvertel.com/images/datasheets/Ag9900M-datasheet-ultra-miniature-isolated-Power-over-Ethernet-POE-module.pdf
- Würth 749022011, datasheet Rev. 002.000: https://www.we-online.com/components/products/datasheet/749022011.pdf
- LoRaWAN device classes, Semtech: https://www.semtech.com/uploads/technology/LoRa/lorawan-device-classes.pdf
